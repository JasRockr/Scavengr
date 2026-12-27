"""
Tests unitarios para infrastructure/database/scanners.py

Prueba los escáneres de metadatos para SQL Server, MySQL y PostgreSQL.
Valida las queries de extracción (los escáneres son internos de la fuente).

Author: Json Rivera
Date: 2025-11-18
"""

import unittest.mock as mock

import pytest

from scavengr.infrastructure.database.connector import DatabaseConnector
from scavengr.infrastructure.database.scanners import (
    MSSQLScanner,
    MySQLScanner,
    PostgreSQLScanner,
)

# ===================================================================
# FIXTURES
# ===================================================================


@pytest.fixture
def mock_mssql_connector():
    """Mock de conector SQL Server."""
    connector = mock.MagicMock(spec=DatabaseConnector)
    connector.connection = mock.MagicMock()
    return connector


@pytest.fixture
def mock_mysql_connector():
    """Mock de conector MySQL."""
    connector = mock.MagicMock(spec=DatabaseConnector)
    connector.connection = mock.MagicMock()
    return connector


@pytest.fixture
def mock_postgresql_connector():
    """Mock de conector PostgreSQL."""
    connector = mock.MagicMock(spec=DatabaseConnector)
    connector.connection = mock.MagicMock()
    return connector


# ===================================================================
# TESTS: MSSQLScanner
# ===================================================================


class TestMSSQLScanner:
    """Tests para el escáner de SQL Server."""

    def test_initialization(self, mock_mssql_connector):
        """Test que el escáner se inicializa correctamente."""
        scanner = MSSQLScanner(mock_mssql_connector)
        assert scanner.connector == mock_mssql_connector

    def test_get_indexes_executes_correct_query(self, mock_mssql_connector):
        """Test que get_indexes ejecuta la query correcta."""
        # Una fila por columna clave: (schema, table, index, type, is_unique, position,
        # column)
        mock_mssql_connector.execute_query.return_value = [
            ("dbo", "usuarios", "idx_email", "NONCLUSTERED", 1, 1, "email"),
        ]

        scanner = MSSQLScanner(mock_mssql_connector)
        result = scanner.get_indexes()

        mock_mssql_connector.execute_query.assert_called_once()
        query = mock_mssql_connector.execute_query.call_args[0][0]
        assert "sys.indexes" in query
        assert "index_id > 0" in query  # Ignorar heaps
        assert result == [
            ("dbo", "usuarios", "idx_email", "nonclustered", True, ["email"], [False])
        ]


# ===================================================================
# TESTS: MySQLScanner
# ===================================================================


class TestMySQLScanner:
    """Tests para el escáner de MySQL."""

    def test_initialization(self, mock_mysql_connector):
        """Test que el escáner se inicializa correctamente."""
        scanner = MySQLScanner(mock_mysql_connector)
        assert scanner.connector == mock_mysql_connector

    def test_get_indexes_executes_correct_query(self, mock_mysql_connector):
        """Test que get_indexes ejecuta la query correcta."""
        # Primero si STATISTICS tiene EXPRESSION; luego una fila por columna:
        # (schema, table, index, type, non_unique, position, column, expression)
        mock_mysql_connector.execute_query.side_effect = [
            [(0,)],
            [("mydb", "usuarios", "idx_email", "BTREE", 0, 1, "email", None)],
        ]

        scanner = MySQLScanner(mock_mysql_connector)
        result = scanner.get_indexes()

        query = mock_mysql_connector.execute_query.call_args[0][0]
        assert "INFORMATION_SCHEMA.STATISTICS" in query
        assert "SEQ_IN_INDEX" in query
        assert result == [
            ("mydb", "usuarios", "idx_email", "btree", True, ["email"], [False])
        ]


# ===================================================================
# TESTS: PostgreSQLScanner
# ===================================================================


class TestPostgreSQLScanner:
    """Tests para el escáner de PostgreSQL."""

    def test_initialization(self, mock_postgresql_connector):
        """Test que el escáner se inicializa correctamente."""
        scanner = PostgreSQLScanner(mock_postgresql_connector)
        assert scanner.connector == mock_postgresql_connector

    def test_get_indexes_executes_correct_query(self, mock_postgresql_connector):
        """Test que get_indexes ejecuta la query correcta."""
        mock_postgresql_connector.execute_query.return_value = [
            ("public", "usuarios", "idx_email", "btree", True, ["email"], [False]),
        ]

        scanner = PostgreSQLScanner(mock_postgresql_connector)
        result = scanner.get_indexes()

        mock_postgresql_connector.execute_query.assert_called_once()
        query = mock_postgresql_connector.execute_query.call_args[0][0]
        # Las expresiones salen de pg_get_indexdef, columna por columna (A3)
        assert "pg_get_indexdef" in query
        assert "pg_catalog.pg_index" in query
        assert result == [
            ("public", "usuarios", "idx_email", "btree", True, ["email"], [False])
        ]


# ===================================================================
# TESTS: Integración de Scanners
# ===================================================================


class TestScannersIntegration:
    """Tests de integración para los escáneres."""

    def test_mssql_scanner_returns_empty_list_when_no_results(
        self, mock_mssql_connector
    ):
        """Test que MSSQL scanner retorna lista vacía cuando no hay resultados."""
        mock_mssql_connector.execute_query.return_value = []

        scanner = MSSQLScanner(mock_mssql_connector)
        result = scanner.get_indexes()

        assert result == []
        assert isinstance(result, list)

    def test_mysql_scanner_returns_empty_list_when_no_results(
        self, mock_mysql_connector
    ):
        """Test que MySQL scanner retorna lista vacía cuando no hay resultados."""
        mock_mysql_connector.execute_query.return_value = []

        scanner = MySQLScanner(mock_mysql_connector)
        result = scanner.get_indexes()

        assert result == []
        assert isinstance(result, list)

    def test_postgresql_scanner_returns_empty_list_when_no_results(
        self, mock_postgresql_connector
    ):
        """Test que PostgreSQL scanner retorna lista vacía cuando no hay resultados."""
        mock_postgresql_connector.execute_query.return_value = []

        scanner = PostgreSQLScanner(mock_postgresql_connector)
        result = scanner.get_indexes()

        assert result == []
        assert isinstance(result, list)

    def test_all_scanners_inherit_from_base(
        self, mock_mssql_connector, mock_mysql_connector, mock_postgresql_connector
    ):
        """Test que todos los scanners heredan de MetadataScanner."""
        from scavengr.infrastructure.database.base_scanner import MetadataScanner

        mssql_scanner = MSSQLScanner(mock_mssql_connector)
        mysql_scanner = MySQLScanner(mock_mysql_connector)
        postgresql_scanner = PostgreSQLScanner(mock_postgresql_connector)

        assert isinstance(mssql_scanner, MetadataScanner)
        assert isinstance(mysql_scanner, MetadataScanner)
        assert isinstance(postgresql_scanner, MetadataScanner)
