"""[M3] Caché central, con clave completa, en JSON, que se limpia sola y se puede
vaciar.

- La caché vive en la carpeta de caché del usuario (o en SCAVENGR_CACHE_DIR), no en el
  directorio actual.
- La clave incluye puerto y usuario: dos instancias del mismo host, o un admin y un
  usuario
  de solo lectura, no comparten caché.
- JSON por defecto: leer la caché no puede ejecutar código (pickle sí).
- Al guardar se borran las entradas vencidas; `clear()` solo borra archivos de la caché.
- `scavengr cache info` y `scavengr cache clear [--expired] [--yes]`.
"""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from scavengr import cli
from scavengr.infrastructure.cache import MetadataCache
from scavengr.infrastructure.cache.metadata_cache import default_cache_dir

CONFIG = {
    "type": "postgresql",
    "host": "h",
    "port": 5433,
    "name": "scv",
    "user": "admin",
    "password": "secreto",
}
DATOS = {
    "columns": [["public", "t", "id", "int", None, None, "NO", None]],
    "primary_keys": [],
}


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    path = tmp_path / "cache"
    monkeypatch.setenv("SCAVENGR_CACHE_DIR", str(path))
    return path


def _envejecer(path, horas):
    """Mueve el timestamp guardado `horas` hacia atrás."""
    datos = json.loads(path.read_text(encoding="utf-8"))
    from datetime import datetime, timedelta

    datos["timestamp"] = (datetime.now() - timedelta(hours=horas)).isoformat()
    path.write_text(json.dumps(datos), encoding="utf-8")


class TestUbicacion:
    def test_variable_de_entorno(self, cache_dir):
        assert default_cache_dir() == cache_dir
        assert MetadataCache().cache_dir == cache_dir

    @pytest.mark.parametrize(
        "plataforma, entorno, esperado",
        [
            (
                "win32",
                {"LOCALAPPDATA": "C:/Users/u/AppData/Local"},
                Path("C:/Users/u/AppData/Local/Scavengr/Cache"),
            ),
            ("linux", {"XDG_CACHE_HOME": "/x/cache"}, Path("/x/cache/scavengr")),
            ("linux", {}, Path.home() / ".cache" / "scavengr"),
            ("darwin", {}, Path.home() / "Library" / "Caches" / "Scavengr"),
        ],
    )
    def test_carpeta_del_sistema(self, monkeypatch, plataforma, entorno, esperado):
        for var in ("SCAVENGR_CACHE_DIR", "LOCALAPPDATA", "XDG_CACHE_HOME"):
            monkeypatch.delenv(var, raising=False)
        for var, valor in entorno.items():
            monkeypatch.setenv(var, valor)
        monkeypatch.setattr(sys, "platform", plataforma)

        assert default_cache_dir() == esperado

    def test_no_usa_el_directorio_actual(self, cache_dir, tmp_path, monkeypatch):
        trabajo = tmp_path / "trabajo"
        trabajo.mkdir()
        monkeypatch.chdir(trabajo)

        MetadataCache().save(CONFIG, DATOS)

        assert not (trabajo / ".scavengr_cache").exists()
        assert len(list(cache_dir.glob("*.json"))) == 1


class TestClave:
    """[M3] La clave incluye puerto y usuario; la contraseña ni entra en la clave ni se
    guarda."""

    @pytest.mark.parametrize("cambio", [{"port": 5432}, {"user": "lector"}])
    def test_puerto_y_usuario_distinguen(self, cache_dir, cambio):
        cache = MetadataCache()
        cache.save(CONFIG, DATOS)

        assert cache.load({**CONFIG, **cambio}) is None
        assert cache.load(CONFIG) is not None

    def test_la_contrasena_no_cambia_la_clave_ni_se_guarda(self, cache_dir):
        cache = MetadataCache()
        cache.save(CONFIG, DATOS)

        assert cache.load({**CONFIG, "password": "otra"}) is not None
        assert "secreto" not in "".join(
            p.read_text(encoding="utf-8") for p in cache_dir.iterdir()
        )


class TestFormato:
    def test_json_por_defecto(self, cache_dir):
        cache = MetadataCache()
        cache.save(CONFIG, DATOS)

        archivo = next(cache_dir.iterdir())
        assert archivo.suffix == ".json"
        assert json.loads(archivo.read_text(encoding="utf-8"))["metadata"] == DATOS

    def test_pickle_obsoleto(self, cache_dir):
        with pytest.warns(DeprecationWarning, match="pickle"):
            MetadataCache(serialization="pickle")

    @pytest.mark.skipif(sys.platform == "win32", reason="permisos POSIX")
    def test_permisos_solo_del_usuario(self, cache_dir):
        MetadataCache().save(CONFIG, DATOS)

        assert cache_dir.stat().st_mode & 0o777 == 0o700
        assert next(cache_dir.iterdir()).stat().st_mode & 0o777 == 0o600


class TestLimpieza:
    def test_guardar_borra_las_vencidas(self, cache_dir):
        cache = MetadataCache()
        cache.save({**CONFIG, "name": "vieja"}, DATOS)
        vieja = next(cache_dir.iterdir())
        _envejecer(vieja, 25)

        cache.save(CONFIG, DATOS)

        assert not vieja.exists()
        assert len(list(cache_dir.iterdir())) == 1

    def test_clear_solo_borra_archivos_de_la_cache(self, cache_dir):
        cache = MetadataCache()
        cache.save(CONFIG, DATOS)
        ajeno = cache_dir / "notas.txt"
        ajeno.write_text("no es de la caché", encoding="utf-8")

        assert cache.clear() == 1
        assert ajeno.exists()

    def test_clear_solo_vencidas(self, cache_dir):
        cache = MetadataCache()
        cache.save({**CONFIG, "name": "vieja"}, DATOS)
        _envejecer(next(cache_dir.iterdir()), 25)
        time.sleep(0.01)
        # Guardar sin podar para tener una vencida y una vigente a la vez
        cache.save(CONFIG, DATOS, prune=False)

        assert cache.clear(expired_only=True) == 1
        assert cache.load(CONFIG) is not None

    def test_list_entries(self, cache_dir):
        cache = MetadataCache()
        cache.save(CONFIG, DATOS)

        (entrada,) = cache.list_entries()

        assert entrada["db"] == {
            "type": "postgresql",
            "host": "h",
            "port": 5433,
            "name": "scv",
            "user": "admin",
        }
        assert entrada["is_valid"] is True and entrada["size_bytes"] > 0


class TestComandoCache:
    def test_info(self, cache_dir, capsys):
        MetadataCache().save(CONFIG, DATOS)

        assert cli.main(["cache", "info"]) == 0
        out = capsys.readouterr().out

        assert str(cache_dir) in out
        assert "1 entrada" in out
        assert "postgresql h:5433/scv (admin)" in out

    def test_info_vacia(self, cache_dir, capsys):
        assert cli.main(["cache", "info"]) == 0
        assert "vacía" in capsys.readouterr().out

    def test_clear_pide_confirmacion(self, cache_dir, capsys, monkeypatch):
        MetadataCache().save(CONFIG, DATOS)
        monkeypatch.setattr("builtins.input", lambda prompt="": "n")

        assert cli.main(["cache", "clear"]) == 0

        assert len(list(cache_dir.glob("*.json"))) == 1
        assert "No se borró nada" in capsys.readouterr().out

    def test_clear_con_yes(self, cache_dir, capsys):
        MetadataCache().save(CONFIG, DATOS)

        assert cli.main(["cache", "clear", "--yes"]) == 0

        assert list(cache_dir.glob("*.json")) == []
        assert "1 entrada" in capsys.readouterr().out

    def test_clear_expired_no_pregunta(self, cache_dir, capsys, monkeypatch):
        cache = MetadataCache()
        cache.save({**CONFIG, "name": "vieja"}, DATOS)
        _envejecer(next(cache_dir.iterdir()), 25)
        monkeypatch.setattr(
            "builtins.input", lambda prompt="": pytest.fail("no debe preguntar")
        )

        assert cli.main(["cache", "clear", "--expired"]) == 0
        assert list(cache_dir.glob("*.json")) == []

    def test_clear_borra_la_cache_antigua_del_directorio_actual(
        self, cache_dir, tmp_path, monkeypatch, capsys
    ):
        """La versión anterior dejaba .scavengr_cache/ en cada directorio de trabajo."""
        trabajo = tmp_path / "proyecto"
        antigua = trabajo / ".scavengr_cache"
        antigua.mkdir(parents=True)
        (antigua / ("a" * 32 + ".pkl")).write_bytes(b"\x80\x04N.")
        (antigua / "otro.txt").write_text("ajeno", encoding="utf-8")
        monkeypatch.chdir(trabajo)

        cli.main(["cache", "info"])
        assert ".scavengr_cache" in capsys.readouterr().out

        assert cli.main(["cache", "clear", "--yes"]) == 0
        assert not (antigua / ("a" * 32 + ".pkl")).exists()
        assert (antigua / "otro.txt").exists()


def _extraer_con_cache(tmp_path, cat=None, **kw):
    from scavengr.application import ExtractMetadata
    from tests.unit.fuente_falsa import catalogo, col, fuente, tabla

    cat = cat or catalogo(tabla("public", "t", [col("id", "int")], pk=["id"]))
    with fuente(cat, **kw) as llamadas:
        result = ExtractMetadata(CONFIG, use_cache=True).execute(
            str(tmp_path / "e.dbml")
        )
    assert result.success, result.error_message
    return result, llamadas


def test_extract_con_cache_usa_la_carpeta_central(cache_dir, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _extraer_con_cache(tmp_path)

    assert len(list(cache_dir.glob("*.json"))) == 1
    assert not (tmp_path / ".scavengr_cache").exists()
    assert os.environ["SCAVENGR_CACHE_DIR"] == str(cache_dir)


class TestCatalogoEnLaCache:
    """Formato 8: la caché guarda el catálogo scavengr.catalog/v1 entero."""

    def test_la_segunda_vez_no_se_conecta(self, cache_dir, tmp_path):
        primero, _ = _extraer_con_cache(
            tmp_path, read_only=False, seguridad=["puede escribir"]
        )
        segundo, llamadas = _extraer_con_cache(tmp_path)

        llamadas["scan"].assert_not_called()
        assert segundo.from_cache is True
        assert segundo.catalog == primero.catalog
        # Sin conexión no hay sesión ni avisos de seguridad que dar
        assert segundo.read_only_session is None
        assert segundo.security_warnings == []
        assert (tmp_path / "e.dbml").read_text(encoding="utf-8").count("Table ") == 1

    def test_guarda_el_catalogo_sin_la_contrasena(self, cache_dir, tmp_path):
        result, _ = _extraer_con_cache(tmp_path)
        (archivo,) = cache_dir.glob("*.json")
        datos = json.loads(archivo.read_text(encoding="utf-8"))

        assert datos["format_version"] == 8
        assert datos["metadata"]["catalog"]["schema_version"] == "scavengr.catalog/v1"
        assert datos["metadata"]["catalog"]["tables"][0]["name"] == "t"
        assert "secreto" not in archivo.read_text(encoding="utf-8")

    def test_entrada_danada_vuelve_a_leer_la_base(self, cache_dir, tmp_path):
        _extraer_con_cache(tmp_path)
        (archivo,) = cache_dir.glob("*.json")
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        datos["metadata"]["catalog"]["tables"] = "no es una lista"
        archivo.write_text(json.dumps(datos), encoding="utf-8")

        result, llamadas = _extraer_con_cache(tmp_path)

        llamadas["scan"].assert_called_once()
        assert result.from_cache is False

    def test_entrada_del_formato_anterior_no_se_usa(self, cache_dir, tmp_path):
        MetadataCache().save(CONFIG, DATOS)
        (archivo,) = cache_dir.glob("*.json")
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        datos["format_version"] = 7
        archivo.write_text(json.dumps(datos), encoding="utf-8")

        result, llamadas = _extraer_con_cache(tmp_path)

        llamadas["scan"].assert_called_once()
        assert result.from_cache is False


class _Fila:
    """Se comporta como pyodbc.Row: secuencia que no es tuple ni list."""

    def __init__(self, *valores):
        self._valores = valores

    def __iter__(self):
        return iter(self._valores)

    def __len__(self):
        return len(self._valores)

    def __getitem__(self, i):
        return self._valores[i]

    def __repr__(self):
        return repr(self._valores)


class TestSerializacion:
    """Lo que vuelve de la caché es lo mismo que se guardó, no su texto."""

    def test_filas_del_driver_vuelven_como_listas(self, cache_dir):
        from decimal import Decimal

        cache = MetadataCache()
        cache.save(
            CONFIG,
            {
                "columns": [
                    _Fila(
                        "dbo",
                        "t",
                        "id",
                        "int",
                        Decimal("10"),
                        Decimal("2.5"),
                        "NO",
                        None,
                    )
                ]
            },
        )

        (fila,) = cache.load(CONFIG)["columns"]

        assert fila == ["dbo", "t", "id", "int", 10, 2.5, "NO", None]

    def test_tipo_desconocido_no_se_guarda_como_texto(self, cache_dir):
        cache = MetadataCache()

        assert cache.save(CONFIG, {"columns": [[object()]]}) is False
        assert list(cache_dir.glob("*.json")) == []
