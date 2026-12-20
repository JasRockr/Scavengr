"""[N31] Las rutas con variables de entorno se expanden; una variable sin definir es un error.

En Windows, `scavengr extract -o "%USERPROFILE%\\Desktop\\x.dbml"` desde PowerShell (que no
expande `%VAR%`) creaba una carpeta llamada `%USERPROFILE%` en el directorio actual y dejaba
ahí la salida.
"""

import sys
from pathlib import Path

import pytest

from scavengr import cli
from scavengr.infrastructure.cache.metadata_cache import default_cache_dir
from scavengr.utils import ConfigError

WINDOWS = sys.platform == "win32"

DBML = """Table ventas.pedidos {
  id int [pk]
}
"""


def expand_path(value, what):
    from scavengr.utils import expand_path as expandir

    return expandir(value, what)


def _var(nombre):
    """Una variable en la sintaxis del sistema: `%X%` en Windows y `$X` en el resto."""
    return f"%{nombre}%" if WINDOWS else f"${nombre}"


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    destino = tmp_path / "destino"
    destino.mkdir()
    monkeypatch.setenv("SCV_DESTINO", str(destino))
    monkeypatch.delenv("SCV_NO_DEFINIDA", raising=False)
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    monkeypatch.chdir(trabajo)
    return destino, trabajo


class TestExpandPath:
    def test_sin_variables_queda_igual(self):
        assert expand_path("salida/esquema.dbml", "Salida") == "salida/esquema.dbml"

    @pytest.mark.parametrize("forma", ["$SCV_DESTINO", "${SCV_DESTINO}"])
    def test_variable_estilo_posix(self, carpeta, forma):
        destino, _ = carpeta
        assert expand_path(f"{forma}/x.dbml", "Salida") == f"{destino}/x.dbml"

    @pytest.mark.skipif(not WINDOWS, reason="%VAR% es la sintaxis de Windows")
    def test_variable_estilo_windows(self, carpeta):
        destino, _ = carpeta
        assert expand_path("%SCV_DESTINO%\\x.dbml", "Salida") == f"{destino}\\x.dbml"

    def test_tilde_es_la_carpeta_del_usuario(self):
        assert expand_path("~/x.dbml", "Salida") == str(Path.home()) + "/x.dbml"

    def test_variable_sin_definir_es_un_error(self, carpeta):
        with pytest.raises(ConfigError) as error:
            expand_path(f"{_var('SCV_NO_DEFINIDA')}/x.dbml", "Archivo de salida (-o)")
        mensaje = str(error.value)
        assert "Archivo de salida (-o)" in mensaje
        assert _var("SCV_NO_DEFINIDA") in mensaje
        assert "no está definida" in mensaje

    def test_signo_de_dolar_que_no_es_variable_queda_igual(self):
        assert expand_path("precios$2026.dbml", "Salida") == "precios$2026.dbml"


class TestCli:
    def test_entrada_con_variable(self, carpeta):
        destino, _ = carpeta
        (destino / "e.dbml").write_text(DBML, encoding="utf-8")
        assert cli.main(["validate", "-i", f"{_var('SCV_DESTINO')}/e.dbml"]) == 0

    def test_salida_con_variable(self, carpeta):
        destino, trabajo = carpeta
        (destino / "e.dbml").write_text(DBML, encoding="utf-8")
        codigo = cli.main(
            [
                "dictionary",
                "-i",
                str(destino / "e.dbml"),
                "-o",
                f"{_var('SCV_DESTINO')}/d.json",
            ]
        )
        assert codigo == 0
        assert (destino / "d.json").is_file()
        assert list(trabajo.iterdir()) == []

    def test_env_file_con_variable(self, carpeta, capsys):
        destino, _ = carpeta
        cli.main(["extract", "--env-file", f"{_var('SCV_DESTINO')}/no-existe.env"])
        error = capsys.readouterr().err
        assert f"{destino}/no-existe.env" in error and "SCV_DESTINO" not in error

    def test_variable_sin_definir_no_crea_carpeta_literal(self, carpeta, capsys):
        destino, trabajo = carpeta
        (destino / "e.dbml").write_text(DBML, encoding="utf-8")
        codigo = cli.main(
            [
                "dictionary",
                "-i",
                str(destino / "e.dbml"),
                "-o",
                f"{_var('SCV_NO_DEFINIDA')}/d.json",
            ]
        )
        assert codigo == 1
        assert list(trabajo.iterdir()) == []
        error = capsys.readouterr().err
        assert _var("SCV_NO_DEFINIDA") in error and "no está definida" in error


class TestCarpetasDeScavengr:
    def test_cache_dir_con_variable(self, carpeta, monkeypatch):
        destino, _ = carpeta
        monkeypatch.setenv("SCAVENGR_CACHE_DIR", f"{_var('SCV_DESTINO')}/cache")
        assert default_cache_dir() == destino / "cache"

    def test_cache_dir_con_variable_sin_definir(self, carpeta, monkeypatch):
        monkeypatch.setenv("SCAVENGR_CACHE_DIR", f"{_var('SCV_NO_DEFINIDA')}/cache")
        with pytest.raises(ConfigError, match="SCAVENGR_CACHE_DIR"):
            default_cache_dir()

    def test_config_dir_con_variable(self, carpeta, monkeypatch):
        destino, _ = carpeta
        monkeypatch.setenv("SCAVENGR_CONFIG_DIR", f"{_var('SCV_DESTINO')}/conf")
        assert cli.default_config_dir() == destino / "conf"

    def test_config_dir_sin_definir_no_rompe_el_comando(
        self, carpeta, monkeypatch, capsys
    ):
        """La bienvenida se calcula antes del comando: un error ahí no puede salir como
        traza ni impedir el comando."""
        destino, _ = carpeta
        (destino / "e.dbml").write_text(DBML, encoding="utf-8")
        monkeypatch.setenv("SCAVENGR_CONFIG_DIR", f"{_var('SCV_NO_DEFINIDA')}/conf")
        monkeypatch.setattr(cli, "_interactive", lambda stream: True)
        monkeypatch.delenv("SCAVENGR_NO_WELCOME", raising=False)
        assert cli.main(["validate", "-i", str(destino / "e.dbml")]) == 0
        assert "SCAVENGR_CONFIG_DIR" in capsys.readouterr().err
