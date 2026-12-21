"""[A1] Precedencia de la configuración y `--env-file` exclusivo.

Con `--env-file` solo cuentan ese archivo y las variables del proceso (el archivo gana).
Sin él: variables del proceso > `.env.local` > `.env` > `~/.scavengr.env`.
"""

import os

import pytest

from scavengr.config.env_config import ConfigError, EnvConfigManager

COMPLETA = {
    "DB_TYPE": "postgresql",
    "DB_NAME": "scv",
    "DB_USER": "u",
    "DB_PASSWORD": "p",
}


def _escribir(path, **values):
    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
    return path


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """cwd y home en carpetas vacías y distintas, sin `DB_*` del proceso; restaura
    os.environ."""
    saved = dict(os.environ)
    for key in [k for k in os.environ if k.startswith("DB_")]:
        monkeypatch.delenv(key)
    cwd = tmp_path / "proyecto"
    home = tmp_path / "home"
    cwd.mkdir()
    home.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    yield {"cwd": cwd, "home": home, "tmp": tmp_path}
    os.environ.clear()
    os.environ.update(saved)


def _tres_archivos(entorno, **extra):
    """`.env.local`, `.env` y el global, cada uno con un DB_HOST distinto."""
    _escribir(entorno["cwd"] / ".env.local", DB_HOST="local", **{**COMPLETA, **extra})
    _escribir(entorno["cwd"] / ".env", DB_HOST="dotenv", **{**COMPLETA, **extra})
    _escribir(
        entorno["home"] / ".scavengr.env", DB_HOST="global", **{**COMPLETA, **extra}
    )


class TestEnvFileExclusivo:
    def test_env_file_gana_al_proceso_y_a_los_tres_archivos(self, entorno, monkeypatch):
        _tres_archivos(entorno)
        monkeypatch.setenv("DB_HOST", "proceso")
        elegido = _escribir(entorno["tmp"] / "lab.env", DB_HOST="elegido", **COMPLETA)

        assert EnvConfigManager(str(elegido)).get_db_config()["host"] == "elegido"

    def test_env_file_no_hereda_la_contrasena_de_otros_archivos(self, entorno):
        _tres_archivos(entorno)
        sin_password = {k: v for k, v in COMPLETA.items() if k != "DB_PASSWORD"}
        elegido = _escribir(
            entorno["tmp"] / "lab.env", DB_HOST="elegido", **sin_password
        )

        with pytest.raises(ConfigError, match="DB_PASSWORD"):
            EnvConfigManager(str(elegido)).get_db_config()

    def test_env_file_completa_con_variables_del_proceso(self, entorno, monkeypatch):
        """Lo que el archivo no define puede venir del proceso (p. ej. la contraseña en
        CI)."""
        monkeypatch.setenv("DB_PASSWORD", "del-proceso")
        sin_password = {k: v for k, v in COMPLETA.items() if k != "DB_PASSWORD"}
        elegido = _escribir(
            entorno["tmp"] / "lab.env", DB_HOST="elegido", **sin_password
        )

        assert (
            EnvConfigManager(str(elegido)).get_db_config()["password"] == "del-proceso"
        )

    def test_env_file_inexistente_es_error(self, entorno):
        _tres_archivos(entorno)

        with pytest.raises(ConfigError, match="no-existe.env"):
            EnvConfigManager(str(entorno["tmp"] / "no-existe.env"))

    def test_env_file_es_el_unico_archivo_cargado(self, entorno):
        _tres_archivos(entorno)
        elegido = _escribir(entorno["tmp"] / "lab.env", DB_HOST="elegido", **COMPLETA)

        assert EnvConfigManager(str(elegido)).loaded_files == [str(elegido)]


class TestPrecedenciaSinEnvFile:
    @pytest.mark.parametrize(
        "presentes, esperado",
        [
            (("proceso", "local", "dotenv", "global"), "proceso"),
            (("local", "dotenv", "global"), "local"),
            (("dotenv", "global"), "dotenv"),
            (("global",), "global"),
        ],
    )
    def test_gana_el_nivel_mas_alto_presente(
        self, entorno, monkeypatch, presentes, esperado
    ):
        if "local" in presentes:
            _escribir(entorno["cwd"] / ".env.local", DB_HOST="local", **COMPLETA)
        if "dotenv" in presentes:
            _escribir(entorno["cwd"] / ".env", DB_HOST="dotenv", **COMPLETA)
        if "global" in presentes:
            _escribir(entorno["home"] / ".scavengr.env", DB_HOST="global", **COMPLETA)
        if "proceso" in presentes:
            monkeypatch.setenv("DB_HOST", "proceso")

        assert EnvConfigManager().get_db_config()["host"] == esperado

    def test_cada_variable_sale_del_nivel_mas_alto_que_la_define(self, entorno):
        """Los niveles se combinan por variable, no por archivo."""
        _escribir(entorno["cwd"] / ".env", DB_HOST="dotenv")
        _escribir(entorno["home"] / ".scavengr.env", DB_HOST="global", **COMPLETA)

        config = EnvConfigManager().get_db_config()

        assert (config["host"], config["user"]) == ("dotenv", "u")

    def test_loaded_files_en_orden_de_prioridad(self, entorno):
        _tres_archivos(entorno)

        assert EnvConfigManager().loaded_files == [
            str(entorno["cwd"] / ".env.local"),
            str(entorno["cwd"] / ".env"),
            str(entorno["home"] / ".scavengr.env"),
        ]


class TestSinEfectosEnElProceso:
    def test_no_modifica_os_environ(self, entorno):
        """La librería lee los archivos sin escribir en las variables del proceso."""
        _tres_archivos(entorno)

        EnvConfigManager().get_db_config()

        assert "DB_HOST" not in os.environ

    def test_dos_gestores_no_se_contaminan(self, entorno):
        """Un segundo gestor no ve como 'del proceso' lo que cargó el primero."""
        primero = _escribir(entorno["tmp"] / "a.env", DB_HOST="a", **COMPLETA)
        segundo = _escribir(entorno["tmp"] / "b.env", **COMPLETA)

        EnvConfigManager(str(primero)).get_db_config()

        with pytest.raises(ConfigError, match="DB_HOST"):
            EnvConfigManager(str(segundo)).get_db_config()


class TestPuertoInvalido:
    def test_db_port_no_numerico_es_error(self, entorno):
        """Antes se cambiaba en silencio por el puerto por defecto, que puede ser otra
        base."""
        elegido = _escribir(
            entorno["tmp"] / "lab.env", DB_HOST="h", DB_PORT="54x3", **COMPLETA
        )

        with pytest.raises(ConfigError, match="DB_PORT"):
            EnvConfigManager(str(elegido)).get_db_config()


class TestCodificacion:
    """Archivos .env creados desde Windows: con BOM (Set-Content -Encoding utf8 en
    PowerShell 5.1) o en UTF-16 (`echo X > .env` en PowerShell 5.1)."""

    TEXTO = "DB_TYPE=postgresql\nDB_HOST=h\nDB_NAME=scv\nDB_USER=u\nDB_PASSWORD=p\n"

    @pytest.mark.parametrize(
        "datos",
        [
            TEXTO.encode("utf-8-sig"),
            TEXTO.replace("\n", "\r\n").encode("utf-16"),
        ],
        ids=["utf8-bom", "utf16"],
    )
    def test_lee_bom_y_utf16(self, entorno, datos):
        path = entorno["tmp"] / "win.env"
        path.write_bytes(datos)

        config = EnvConfigManager(str(path)).get_db_config()

        assert (config["type"], config["host"]) == ("postgresql", "h")

    def test_codificacion_ilegible_es_config_error(self, entorno):
        path = entorno["tmp"] / "latin1.env"
        path.write_bytes("DB_PASSWORD=contraseña\n".encode("latin-1"))

        with pytest.raises(ConfigError, match="latin1.env"):
            EnvConfigManager(str(path))
