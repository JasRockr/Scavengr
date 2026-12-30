"""La fachada ``import scavengr as sg`` (PR 1f).

Decisiones del autor (26 dic 2026):

- Funciones directas: ``sg.scan``, ``sg.load``, ``sg.export``, ``sg.dictionary`` y
  ``sg.report``. Los errores se lanzan como ``ScavengrError`` tipados; los resultados
  traen sus avisos.
- ``sg.scan`` acepta una URL de SQLAlchemy (texto o ``URL``), un ``Engine``, el dict
  de configuración o nada (la configuración de la CLI), o ``env_file=``. Con URL o
  dict arma el Engine de solo lectura de ``extract``. La contraseña nunca aparece en
  un log ni en un error.
- Los riesgos de la conexión se avisan con ``warnings.warn(ScavengrSecurityWarning)``.
- Los nombres de primer nivel de la 0.0.5 siguen, con ``DeprecationWarning``.
"""

import json
import logging
import subprocess
import sys
import tomllib
import warnings
from pathlib import Path
from unittest import mock

import pytest
from sqlalchemy import Engine
from sqlalchemy.engine import URL

import scavengr as sg
from scavengr.application.classification import classify_catalog
from scavengr.infrastructure.source import ScanResult
from scavengr.utils import exceptions as E
from tests.unit.fuente_falsa import catalogo, col, fk, tabla

RAIZ = Path(__file__).resolve().parents[2]
SECRETA = "Secr3ta!;x=1"


@pytest.fixture
def cat():
    return catalogo(
        tabla(
            "public",
            "clientes",
            [col("id", nullable=False), col("email", "character varying(255)")],
            pk=["id"],
        ),
        tabla(
            "ventas",
            "pedidos",
            [col("id", nullable=False), col("cliente_id")],
            pk=["id"],
            fks=[fk(["cliente_id"], "public", "clientes", ["id"])],
        ),
    )


@pytest.fixture
def fuente(cat):
    """``scan`` y ``create_engine_from_config`` falsos; devuelve los mocks."""
    engine = mock.MagicMock(name="engine")
    with (
        mock.patch(
            "scavengr.infrastructure.source.create_engine_from_config",
            return_value=engine,
        ) as crear,
        mock.patch(
            "scavengr.infrastructure.source.scan",
            return_value=ScanResult(catalog=cat, read_only=True),
        ) as escanear,
    ):
        yield {"engine": engine, "crear": crear, "scan": escanear}


# ------------------------------------------------------------------ superficie


class TestSuperficie:
    def test_funciones_y_tipos_publicos(self):
        for nombre in (
            "scan",
            "load",
            "export",
            "dictionary",
            "report",
            "Catalog",
            "CatalogWarning",
            "ExportResult",
            "DictionaryResult",
            "ReportResult",
            "ScavengrError",
            "ScavengrSecurityWarning",
            "__version__",
        ):
            assert nombre in sg.__all__, nombre
            assert getattr(sg, nombre) is not None

    def test_advertencia_de_seguridad_es_user_warning(self):
        assert issubclass(sg.ScavengrSecurityWarning, UserWarning)

    def test_import_liviano(self):
        """``import scavengr`` no carga pydantic, SQLAlchemy ni pydbml: la CLI
        arranca rápido y quien solo quiere la versión no paga lo demás."""
        codigo = (
            "import sys, scavengr; "
            "print([m for m in ('pydantic', 'sqlalchemy', 'pydbml', 'openpyxl') "
            "if m in sys.modules])"
        )
        salida = subprocess.run(
            [sys.executable, "-c", codigo],
            capture_output=True,
            text=True,
            check=True,
            cwd=RAIZ,
        ).stdout
        assert salida.strip() == "[]"

    def test_py_typed(self):
        assert (RAIZ / "scavengr" / "py.typed").is_file()
        texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
        datos = tomllib.loads(texto)["tool"]["setuptools"]["package-data"]
        assert "py.typed" in datos["scavengr"]

    def test_nombre_desconocido(self):
        with pytest.raises(AttributeError):
            sg.NoExiste  # noqa: B018


class TestNombresViejos:
    @pytest.mark.parametrize(
        "nombre, ruta",
        [
            ("DBMLParser", "scavengr.infrastructure.parsers"),
            ("DBMLFormatter", "scavengr.infrastructure.formatters"),
            ("OutputWriter", "scavengr.infrastructure.exporters"),
            ("DatabaseConnector", "scavengr.infrastructure.database"),
            ("MetadataScanner", "scavengr.infrastructure.database"),
            ("EnvConfigManager", "scavengr.config.env_config"),
            ("Column", "scavengr.core.entities"),
            ("Table", "scavengr.core.entities"),
            ("Relationship", "scavengr.core.entities"),
            ("Index", "scavengr.core.entities"),
            ("DatabaseSchema", "scavengr.core.entities"),
        ],
    )
    def test_siguen_con_aviso(self, nombre, ruta):
        import importlib

        with pytest.warns(DeprecationWarning, match=ruta) as avisos:
            objeto = getattr(sg, nombre)
        assert objeto is getattr(importlib.import_module(ruta), nombre)
        assert nombre not in sg.__all__
        assert "scavengr." in str(avisos[0].message)

    def test_los_nuevos_sin_aviso(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert sg.Catalog.__name__ == "Catalog"
            assert sg.ExportResult.__name__ == "ExportResult"


# ------------------------------------------------------------------------ scan


class TestScan:
    def test_con_la_configuracion(self, fuente, cat):
        config = {"type": "postgresql", "host": "h", "name": "scv", "user": "u"}
        assert sg.scan(config) == classify_catalog(cat)
        fuente["crear"].assert_called_once_with(config)
        fuente["scan"].assert_called_once()
        fuente["engine"].dispose.assert_called_once()  # el Engine propio se libera

    def test_con_url_de_texto(self, fuente):
        sg.scan(
            f"postgresql+psycopg2://lector:{SECRETA.replace(';', '%3B')}@h:5433/scv"
        )
        assert fuente["crear"].call_args.args[0] == {
            "type": "postgresql",
            "host": "h",
            "port": 5433,
            "name": "scv",
            "user": "lector",
            "password": SECRETA,
        }

    def test_con_url_de_sqlalchemy(self, fuente):
        url = URL.create(
            "mssql+pyodbc",
            username="lector",
            password=SECRETA,
            host="h",
            port=14333,
            database="scv",
            query={
                "driver": "ODBC Driver 18 for SQL Server",
                "TrustServerCertificate": "yes",
                "Encrypt": "no",
            },
        )
        sg.scan(url)
        config = fuente["crear"].call_args.args[0]
        assert config["type"] == "mssql" and config["password"] == SECRETA
        assert config["driver"] == "ODBC Driver 18 for SQL Server"
        assert config["trust_server_certificate"] == "yes"
        assert config["encrypt"] == "no"

    @pytest.mark.parametrize(
        "url, motor",
        [("mysql+mysqlconnector://u@h/scv", "mysql"), ("mariadb://u@h/scv", "mysql")],
    )
    def test_mysql_y_mariadb(self, fuente, url, motor):
        sg.scan(url)
        assert fuente["crear"].call_args.args[0]["type"] == motor

    def test_odbc_connect_no(self, fuente):
        url = f"mssql+pyodbc:///?odbc_connect=DRIVER%3Dx%3BPWD%3D{SECRETA}"
        with pytest.raises(E.ConfigError, match="odbc_connect") as err:
            sg.scan(url)
        assert SECRETA not in str(err.value)
        fuente["crear"].assert_not_called()

    def test_url_invalida_sin_mostrar_la_contrasena(self, fuente):
        with pytest.raises(E.ConfigError) as err:
            sg.scan(f"::no es una url:{SECRETA}")
        assert SECRETA not in str(err.value)

    def test_motor_no_soportado(self, fuente):
        with pytest.raises(E.UnsupportedSource):
            sg.scan("sqlite:///x.db")

    def test_con_engine_propio(self, fuente, cat):
        engine = mock.MagicMock(spec=Engine, name="engine_propio")
        engine.dialect = mock.MagicMock(name="dialecto")
        engine.dialect.name = "mssql"
        assert sg.scan(engine) == classify_catalog(cat)
        fuente["crear"].assert_not_called()
        engine.dispose.assert_not_called()  # es de quien llama

    def test_engine_propio_sin_solo_lectura_avisa(self, fuente, cat):
        fuente["scan"].return_value = ScanResult(catalog=cat, read_only=False)
        engine = mock.MagicMock(spec=Engine, name="engine_propio")
        engine.dialect = mock.MagicMock(name="dialecto")
        engine.dialect.name = "postgresql"
        with pytest.warns(sg.ScavengrSecurityWarning, match="solo lectura"):
            sg.scan(engine)

    def test_riesgos_de_la_conexion(self, fuente, cat):
        fuente["scan"].return_value = ScanResult(
            catalog=cat,
            read_only=False,
            security_warnings=["El usuario de la conexión puede escribir"],
        )
        with pytest.warns(sg.ScavengrSecurityWarning, match="puede escribir"):
            sg.scan({"type": "mssql", "host": "h"})

    def test_sin_nada_lee_la_configuracion_de_la_cli(
        self, fuente, tmp_path, monkeypatch
    ):
        for clave in [k for k in __import__("os").environ if k.startswith("DB_")]:
            monkeypatch.delenv(clave)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("USERPROFILE", str(tmp_path))
        (tmp_path / ".env").write_text(
            "DB_TYPE=postgresql\nDB_HOST=h\nDB_NAME=scv\nDB_USER=u\nDB_PASSWORD=p\n",
            encoding="utf-8",
        )
        sg.scan()
        config = fuente["crear"].call_args.args[0]
        assert (config["type"], config["host"], config["name"]) == (
            "postgresql",
            "h",
            "scv",
        )

    def test_env_file(self, fuente, tmp_path):
        env = tmp_path / "lector.env"
        env.write_text(
            "DB_TYPE=mysql\nDB_HOST=h\nDB_NAME=scv\nDB_USER=u\nDB_PASSWORD=p\n",
            encoding="utf-8",
        )
        sg.scan(env_file=env)
        assert fuente["crear"].call_args.args[0]["type"] == "mysql"

    def test_configuracion_incompleta(self, fuente, tmp_path):
        env = tmp_path / "x.env"
        env.write_text("DB_HOST=h\n", encoding="utf-8")
        with pytest.raises(E.ConfigError, match="DB_TYPE"):
            sg.scan(env_file=env)
        fuente["crear"].assert_not_called()

    def test_fuente_y_env_file_a_la_vez(self, fuente, tmp_path):
        with pytest.raises(E.ConfigError, match="env_file"):
            sg.scan({"type": "postgresql"}, env_file=tmp_path / "x.env")

    def test_la_contrasena_no_va_a_los_logs(self, fuente, caplog):
        with caplog.at_level(logging.DEBUG, logger="scavengr"):
            sg.scan(f"postgresql://u:{SECRETA.replace(';', '%3B')}@h/scv")
        assert SECRETA not in caplog.text
        assert "%3B" not in caplog.text

    def test_progreso(self, fuente):
        pasos = []
        sg.scan({"type": "postgresql", "host": "h"}, progress=pasos.append)
        assert fuente["scan"].call_args.kwargs["progress"] == pasos.append


# ------------------------------------------------------------ load y export


class TestLoadYExport:
    def test_export_dbml(self, cat, tmp_path):
        r = sg.export(cat, tmp_path / "esquema.dbml")
        assert isinstance(r, sg.ExportResult)
        assert (r.format, r.path) == ("dbml", tmp_path / "esquema.dbml")
        assert (r.tables, r.columns, r.relationships, r.indexes) == (2, 4, 1, 0)
        assert r.file_size == r.path.stat().st_size
        assert r.warnings == []
        assert "// scavengr-catalog v1 sha256=" in r.path.read_text("utf-8")

    def test_export_json(self, cat, tmp_path):
        r = sg.export(cat, str(tmp_path / "esquema.json"))
        assert r.format == "json"
        assert r.path.read_text("utf-8") == cat.to_json()

    def test_export_avisa_lo_que_el_dbml_no_puede_escribir(self, tmp_path):
        con_hueco = catalogo(
            tabla("s", "t", [col("id")], pk=["id"], fks=[fk(["id"], "s", "t", ["id"])])
        )
        r = sg.export(con_hueco, tmp_path / "e.dbml")
        assert r.warnings and "sus propias columnas" in " ".join(r.warnings)
        assert sg.export(con_hueco, tmp_path / "e.json").warnings == []

    def test_export_otra_extension(self, cat, tmp_path):
        with pytest.raises(E.InvalidFormatError):
            sg.export(cat, tmp_path / "esquema.txt")
        assert not (tmp_path / "esquema.txt").exists()

    def test_export_nombre_del_proyecto(self, cat, tmp_path):
        sg.export(cat, tmp_path / "a.dbml")
        assert 'Project "scv"' in (tmp_path / "a.dbml").read_text("utf-8")
        sg.export(cat, tmp_path / "b.dbml", project_name="ERP")
        assert 'Project "ERP"' in (tmp_path / "b.dbml").read_text("utf-8")

    @pytest.mark.parametrize("nombre", ["esquema.dbml", "esquema.json"])
    def test_ida_y_vuelta(self, cat, tmp_path, nombre):
        sg.export(cat, tmp_path / nombre)
        assert sg.load(tmp_path / nombre) == cat

    def test_load_que_no_existe(self, tmp_path):
        with pytest.raises(E.FileNotFoundError):
            sg.load(tmp_path / "no.json")


# --------------------------------------------------------- dictionary y report


class TestDiccionarioEInforme:
    def test_dictionary_desde_el_catalogo(self, cat, tmp_path):
        r = sg.dictionary(cat, tmp_path / "d.json")
        assert isinstance(r, sg.DictionaryResult) and r.success
        assert r.entries_count == 4 and r.format == "json"
        assert len(json.loads((tmp_path / "d.json").read_text("utf-8"))) == 4

    def test_dictionary_desde_un_archivo(self, cat, tmp_path):
        sg.export(cat, tmp_path / "e.dbml")
        r = sg.dictionary(tmp_path / "e.dbml", tmp_path / "d.xlsx")
        assert r.format == "excel"

    def test_dictionary_formato_explicito(self, cat, tmp_path):
        r = sg.dictionary(cat, tmp_path / "d.txt", format="csv")
        assert r.format == "csv"

    def test_dictionary_errores_tipados(self, cat, tmp_path):
        with pytest.raises(E.InvalidFormatError):
            sg.dictionary(cat, tmp_path / "d.xls")
        with pytest.raises(E.FileNotFoundError):
            sg.dictionary(tmp_path / "no.dbml", tmp_path / "d.json")
        malo = tmp_path / "malo.dbml"
        malo.write_text("Table t {\n  id int [pk\n}\n", "utf-8")
        with pytest.raises(E.InvalidDBML, match="línea"):
            sg.dictionary(malo, tmp_path / "d.json")

    def test_report(self, cat, tmp_path):
        r = sg.report(cat, tmp_path / "r.json")
        assert isinstance(r, sg.ReportResult) and r.success
        assert r.tables_analyzed == 2

    def test_report_errores_tipados(self, cat, tmp_path):
        with pytest.raises(E.InvalidFormatError):
            sg.report(cat, tmp_path / "r.csv")
        with pytest.raises(E.InvalidCatalog):
            (tmp_path / "x.json").write_text("{", "utf-8")
            sg.report(tmp_path / "x.json", tmp_path / "r.json")
