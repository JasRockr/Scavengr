"""El conector solo lee: nunca escribe ni confirma una transacción (PR 10f, seguridad).

``DatabaseConnector.execute_query`` es API pública y hacía ``commit`` de cualquier
consulta que no empezara por ``SELECT``: quien usara la librería podía borrar datos con
ella, y en SQL Server ninguna sesión de solo lectura lo frenaba. Ahora solo ejecuta
consultas que empiezan por ``SELECT`` (después de espacios y comentarios), nunca hace
``commit``, y lo demás se rechaza sin llegar al motor. Como ningún conector activa
``autocommit``, una escritura que pasara por un ``SELECT … INTO`` queda en una
transacción que se revierte al cerrar.
"""

from unittest import mock

import pytest

from scavengr.infrastructure.database.connector import PostgreSQLConnector
from scavengr.utils.exceptions import ProcessingError

# Prueban a propósito los conectores y fábricas de la 0.0.5, obsoletos hasta la 0.7
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*se quitará en la 0.7:DeprecationWarning"
)


@pytest.fixture
def conector():
    c = PostgreSQLConnector(
        {"type": "postgresql", "host": "h", "name": "n", "user": "u", "password": "p"}
    )
    c.connection = mock.MagicMock()
    c.cursor = mock.MagicMock()
    c.cursor.fetchall.return_value = [(1,)]
    return c


@pytest.mark.parametrize(
    "consulta",
    [
        "SELECT 1",
        "  select 1",
        "-- comentario\nSELECT 1",
        "/* comentario */ SELECT 1",
    ],
)
def test_lee_y_devuelve_las_filas_sin_commit(conector, consulta):
    assert conector.execute_query(consulta) == [(1,)]
    conector.cursor.execute.assert_called_once()
    conector.connection.commit.assert_not_called()


@pytest.mark.parametrize(
    "consulta",
    [
        "DELETE FROM clientes",
        "UPDATE clientes SET x = 1",
        "INSERT INTO t VALUES (1)",
        "DROP TABLE clientes",
        "TRUNCATE clientes",
        "WITH x AS (SELECT 1) DELETE FROM clientes",
        "EXEC sp_algo",
        "-- SELECT\nDELETE FROM clientes",
        "",
    ],
)
def test_rechaza_lo_que_no_es_una_lectura_sin_ejecutarlo(conector, consulta):
    with pytest.raises(ProcessingError, match="solo ejecuta consultas de lectura"):
        conector.execute_query(consulta)
    conector.cursor.execute.assert_not_called()
    conector.connection.commit.assert_not_called()


def test_un_error_del_motor_no_se_confirma(conector):
    conector.cursor.execute.side_effect = RuntimeError("fallo del driver")
    with pytest.raises(ProcessingError):
        conector.execute_query("SELECT 1")
    conector.connection.commit.assert_not_called()
