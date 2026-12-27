"""[M1] Las excepciones de la API pública heredan de ``ScavengrError`` (PR 10g).

El revisor de la puerta de la Fase 0 encontró ``ValueError``, ``RuntimeError``,
``ImportError`` y ``PermissionError`` donde ``CLAUDE.md`` pide excepciones tipadas. Las
nuevas heredan además del tipo de Python que reemplazan: quien hoy captura
``ValueError`` o ``ImportError`` no nota el cambio.
"""

import ast
import builtins
from pathlib import Path
from unittest import mock

import pytest

from scavengr.utils import exceptions as E

# Prueban a propósito los conectores y fábricas de la 0.0.5, obsoletos hasta la 0.7
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*se quitará en la 0.7:DeprecationWarning"
)

RAIZ = Path(__file__).resolve().parents[2]

# Las únicas excepciones de Python que el paquete lanza a propósito
PERMITIDAS = {
    # Método abstracto: la convención de Python para "las hijas deben implementarlo"
    ("scavengr/infrastructure/database/connector.py", "NotImplementedError"),
    # Se lanza al importar, antes de cargar el resto del paquete, que en un Python
    # viejo ni siquiera se puede importar
    ("scavengr/__init__.py", "RuntimeError"),
    # Validadores de Pydantic: es su forma de rechazar un valor; Pydantic lo convierte
    # en ValidationError y parse_catalog lo entrega como InvalidCatalog
    ("scavengr/catalog.py", "ValueError"),
    # __getattr__ de un módulo (PEP 562): Python exige AttributeError para un nombre
    # que no existe; cualquier otra excepción rompe hasattr() y getattr() con default
    ("scavengr/__init__.py", "AttributeError"),
}


def test_ningun_raise_de_python_fuera_de_las_permitidas():
    propias = {
        n
        for n in dir(E)
        if isinstance(getattr(E, n), type)
        and issubclass(getattr(E, n), E.ScavengrError)
    }
    encontradas = []
    for archivo in sorted((RAIZ / "scavengr").rglob("*.py")):
        ruta = archivo.relative_to(RAIZ).as_posix()
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        importa_propia = {
            alias.asname or alias.name
            for nodo in ast.walk(arbol)
            if isinstance(nodo, ast.ImportFrom)
            and (nodo.module or "").split(".")[-1] == "exceptions"
            for alias in nodo.names
        } | {
            alias.asname or alias.name
            for nodo in ast.walk(arbol)
            if isinstance(nodo, ast.ImportFrom) and nodo.module == "scavengr.utils"
            for alias in nodo.names
        }
        for nodo in ast.walk(arbol):
            if not (isinstance(nodo, ast.Raise) and nodo.exc is not None):
                continue
            exc = nodo.exc.func if isinstance(nodo.exc, ast.Call) else nodo.exc
            nombre = ast.unparse(exc).split(".")[-1]
            if nombre in propias and (
                nombre in importa_propia or ruta.endswith("exceptions.py")
            ):
                continue
            if nombre not in dir(builtins):
                continue  # una excepción re-lanzada por nombre de variable
            if (ruta, nombre) in PERMITIDAS:
                continue
            # _to_json es privado y save() captura su TypeError y lo avisa
            if ruta.endswith("metadata_cache.py") and nombre == "TypeError":
                continue
            encontradas.append(f"{ruta}:{nodo.lineno} {nombre}")
    assert encontradas == []


@pytest.mark.parametrize(
    "clase, base",
    [
        ("UnsupportedSource", ValueError),
        ("InvalidDBML", ValueError),
        ("InputTooLarge", ValueError),
        ("InvalidSchema", ValueError),
        ("MissingDependency", ImportError),
        ("NotWritable", PermissionError),
        ("InvalidFormatError", ValueError),
        ("FileNotFoundError", builtins.FileNotFoundError),
    ],
)
def test_heredan_de_scavengr_y_del_tipo_que_reemplazan(clase, base):
    tipo = getattr(E, clase)
    assert issubclass(tipo, E.ScavengrError) and issubclass(tipo, base)


def test_motor_no_soportado():
    from scavengr.infrastructure.database.connector import create_connector

    with pytest.raises(E.UnsupportedSource, match="(?i)oracle"):
        create_connector({"type": "oracle"})


def test_dbml_vacio_e_ilegible(tmp_path):
    from scavengr.infrastructure.parsers.dbml_parser import DBMLParser

    vacio = tmp_path / "vacio.dbml"
    vacio.write_text("", encoding="utf-8")
    with pytest.raises(E.InvalidDBML, match="vacío"):
        DBMLParser(str(vacio)).parse()

    roto = tmp_path / "roto.dbml"
    roto.write_text("Table t {\n  id int\n}\n", encoding="utf-8")
    parser = DBMLParser(str(roto))
    with mock.patch.object(parser, "_parse_tables", side_effect=KeyError("x")):
        with pytest.raises(E.InvalidDBML) as error:
            parser.parse()
    assert isinstance(error.value.__cause__, KeyError)  # la causa no se pierde


def test_dbml_que_no_existe(tmp_path):
    from scavengr.infrastructure.parsers.dbml_parser import DBMLParser

    with pytest.raises(E.FileNotFoundError):
        DBMLParser(str(tmp_path / "no.dbml")).parse()


def test_formato_de_salida_y_serializacion():
    from scavengr.infrastructure.cache.metadata_cache import MetadataCache
    from scavengr.infrastructure.exporters.output_writer import OutputWriter

    with pytest.raises(E.InvalidFormatError):
        OutputWriter("x.txt", "txt").write([])
    with pytest.raises(E.InvalidFormatError):
        MetadataCache(serialization="yaml")


def test_formatter_sin_esquema_y_fk_despareja():
    from scavengr.core.entities import Relationship
    from scavengr.infrastructure.formatters.dbml_formatter import DBMLFormatter

    with pytest.raises(E.InvalidSchema):
        DBMLFormatter(None).format()
    with pytest.raises(E.InvalidSchema):
        Relationship(
            from_table="a",
            from_column="x",
            to_table="b",
            to_column="y",
            columns=["x", "z"],
            ref_columns=["y"],
        )


def test_driver_que_falta(monkeypatch):
    from scavengr.infrastructure.database import connector as modulo

    monkeypatch.setattr(modulo, "PGSQL_AVAILABLE", False)
    monkeypatch.setattr(modulo, "PGSQL_IMPORT_ERROR", None)
    c = modulo.PostgreSQLConnector(
        {"type": "postgresql", "host": "h", "name": "n", "user": "u", "password": "p"}
    )
    with pytest.raises(E.MissingDependency, match=r"scavengr\[postgres\]"):
        c.connect()


def test_carpeta_sin_permiso(monkeypatch, tmp_path):
    from scavengr.infrastructure.exporters.output_writer import OutputWriter

    monkeypatch.setattr("os.access", lambda *a, **k: False)
    with pytest.raises(E.NotWritable):
        OutputWriter(str(tmp_path / "x.json"), "json").write([])
