"""Los conectores y las fábricas de la 0.0.5 quedan obsoletos (PR 1c2).

``extract`` lee la base con la fuente de SQLAlchemy. Decisión del autor (22 dic
2026): avisan ``create_connector``, ``create_scanner`` y las clases de conector, y se
quitan en la 0.7. Las clases de escáner no avisan: la fuente nueva reusa su SQL.
"""

import warnings
from unittest import mock

import pytest

from scavengr.infrastructure import database
from scavengr.infrastructure.database import connector as connector_mod
from scavengr.infrastructure.source import native

CONFIG = {
    "type": "postgresql",
    "host": "h",
    "name": "scv",
    "user": "u",
    "password": "p",
}


def _avisos(funcion):
    with warnings.catch_warnings(record=True) as capturados:
        warnings.simplefilter("always")
        resultado = funcion()
    return resultado, [w for w in capturados if w.category is DeprecationWarning]


@pytest.mark.parametrize(
    "clase",
    [
        database.PostgreSQLConnector,
        database.MySQLConnector,
        database.MSSQLConnector,
        database.SQLServerConnector,
    ],
)
def test_cada_conector_avisa_al_crearse(clase):
    _, avisos = _avisos(lambda: clase(CONFIG))
    (aviso,) = avisos
    texto = str(aviso.message)
    assert clase.__name__ in texto
    assert "0.7" in texto and "create_engine_from_config" in texto
    # Apunta a quien lo creó, no a Scavengr
    assert aviso.filename == __file__


@pytest.mark.parametrize("tipo", ["postgresql", "mysql", "mssql"])
def test_create_connector_avisa_una_sola_vez(tipo):
    conector, avisos = _avisos(
        lambda: database.create_connector({**CONFIG, "type": tipo})
    )
    (aviso,) = avisos
    assert str(aviso.message).startswith("create_connector está obsoleto")
    assert aviso.filename == __file__
    assert isinstance(conector, database.DatabaseConnector)


def test_create_scanner_avisa():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        conector = database.PostgreSQLConnector(CONFIG)
    escaner, avisos = _avisos(lambda: database.create_scanner(conector))
    (aviso,) = avisos
    assert "create_scanner" in str(aviso.message) and "scan" in str(aviso.message)
    assert isinstance(escaner, database.PostgreSQLScanner)


def test_la_fuente_nueva_no_avisa():
    """El adaptador de la fuente hereda de DatabaseConnector y usa los escáneres."""

    def crear():
        consultas = native.ConnectionQueries(mock.MagicMock())
        return [
            native.scanner_for(t, consultas) for t in ("postgresql", "mysql", "mssql")
        ]

    _, avisos = _avisos(crear)
    assert avisos == []


def test_connection_manager_no_avisa_dos_veces():
    """ConnectionManager ya avisa al crearse; su conector no repite el aviso."""
    _, avisos = _avisos(lambda: connector_mod._create_connector(CONFIG))
    assert avisos == []
