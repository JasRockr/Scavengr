"""Tests unitarios para infrastructure/database/connector.py.

Tests para conectores de base de datos (PostgreSQL, MySQL, MSSQL) y
gestión de conexiones sin conexiones reales.

Cobertura:
- Creación de conectores específicos por motor de BD
- Establecimiento de conexiones (mockeadas)
- Manejo de errores de conexión
- Cierre de conexiones
- Validación de estado de conexión
- Ejecución de queries
- Gestor de conexiones (ConnectionManager)

Author: Json Rivera
Date: 2025-11-18
"""

from unittest import mock

import pytest

from scavengr.infrastructure.database.connector import (
    ConnectionManager,
    DatabaseConnector,
    MSSQLConnector,
    MySQLConnector,
    PostgreSQLConnector,
    create_connector,
)
from scavengr.utils.exceptions import ConnectionFailed, ProcessingError, ScavengrError

# Prueban a propósito los conectores y fábricas de la 0.0.5, obsoletos hasta la 0.7
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*se quitará en la 0.7:DeprecationWarning"
)


class DriverError(Exception):
    """Error de driver simulado; evita depender de que el driver esté instalado."""


@pytest.fixture
def postgresql_config():
    """Configuración de prueba para PostgreSQL."""
    return {
        "type": "postgresql",
        "host": "localhost",
        "name": "test_db",
        "user": "postgres",
        "password": "password123",
        "port": 5432,
    }


@pytest.fixture
def mysql_config():
    """Configuración de prueba para MySQL."""
    return {
        "type": "mysql",
        "host": "localhost",
        "name": "test_db",
        "user": "root",
        "password": "password123",
        "port": 3306,
    }


@pytest.fixture
def mssql_config():
    """Configuración de prueba para SQL Server."""
    return {
        "type": "mssql",
        "host": "localhost",
        "name": "test_db",
        "user": "sa",
        "password": "Password123!",
        "driver": "ODBC Driver 17 for SQL Server",
    }


class TestDatabaseConnectorBase:
    """Tests para la clase base DatabaseConnector."""

    def test_init_creates_instance(self, postgresql_config):
        """Debe crear instancia con configuración."""
        connector = DatabaseConnector(postgresql_config)

        assert connector.config == postgresql_config
        assert connector.connection is None
        assert connector.cursor is None

    def test_connect_not_implemented(self, postgresql_config):
        """Debe lanzar NotImplementedError en clase base."""
        connector = DatabaseConnector(postgresql_config)

        with pytest.raises(NotImplementedError) as exc_info:
            connector.connect()

        assert "debe ser implementado" in str(exc_info.value).lower()

    def test_is_connected_returns_false_initially(self, postgresql_config):
        """Debe retornar False cuando no hay conexión."""
        connector = DatabaseConnector(postgresql_config)

        assert connector.is_connected() is False

    def test_is_connected_returns_true_when_connected(self, postgresql_config):
        """Debe retornar True cuando existe conexión."""
        connector = DatabaseConnector(postgresql_config)
        connector.connection = mock.MagicMock()

        assert connector.is_connected() is True

    def test_close_closes_connection(self, postgresql_config):
        """Debe cerrar conexión cuando existe."""
        connector = DatabaseConnector(postgresql_config)
        mock_connection = mock.MagicMock()
        connector.connection = mock_connection

        connector.close()

        mock_connection.close.assert_called_once()
        assert connector.connection is None
        assert connector.cursor is None

    def test_close_handles_none_connection(self, postgresql_config):
        """Debe manejar correctamente cuando connection es None."""
        connector = DatabaseConnector(postgresql_config)
        connector.connection = None

        # No debe lanzar excepción
        connector.close()

        assert connector.connection is None

    def test_close_error_va_al_log_y_no_a_la_consola(
        self, postgresql_config, capsys, caplog
    ):
        """Si cerrar falla, la librería no imprime: avisa por logging y suelta la
        conexión."""
        connector = DatabaseConnector(postgresql_config)
        mock_connection = mock.MagicMock()
        mock_connection.close.side_effect = DriverError("socket roto")
        connector.connection = mock_connection
        connector.cursor = mock.MagicMock()

        with caplog.at_level(
            "WARNING", logger="scavengr.infrastructure.database.connector"
        ):
            connector.close()

        assert capsys.readouterr().out == ""
        assert "socket roto" in caplog.text
        assert connector.connection is None
        assert connector.cursor is None

    def test_execute_query_raises_without_connection(self, postgresql_config):
        """Debe lanzar excepción si no hay conexión."""
        connector = DatabaseConnector(postgresql_config)

        with pytest.raises(ConnectionFailed) as exc_info:
            connector.execute_query("SELECT 1")

        assert "no hay una conexión" in str(exc_info.value).lower()

    def test_execute_query_select(self, postgresql_config):
        """Debe ejecutar query SELECT correctamente."""
        connector = DatabaseConnector(postgresql_config)
        mock_connection = mock.MagicMock()
        mock_cursor = mock.MagicMock()
        mock_cursor.fetchall.return_value = [(1, "test")]

        connector.connection = mock_connection
        connector.cursor = mock_cursor

        result = connector.execute_query("SELECT id, name FROM users")

        mock_cursor.execute.assert_called_once_with("SELECT id, name FROM users")
        mock_cursor.fetchall.assert_called_once()
        assert result == [(1, "test")]

    def test_execute_query_with_params(self, postgresql_config):
        """Debe ejecutar query con parámetros."""
        connector = DatabaseConnector(postgresql_config)
        mock_connection = mock.MagicMock()
        mock_cursor = mock.MagicMock()
        mock_cursor.fetchall.return_value = [(1,)]

        connector.connection = mock_connection
        connector.cursor = mock_cursor

        result = connector.execute_query(
            "SELECT id FROM users WHERE name = %s", ["test"]
        )

        mock_cursor.execute.assert_called_once_with(
            "SELECT id FROM users WHERE name = %s", ["test"]
        )
        assert result == [(1,)]

    def test_execute_query_rechaza_insert(self, postgresql_config):
        """Un INSERT no se ejecuta ni se confirma: el conector solo lee (PR 10f)."""
        connector = DatabaseConnector(postgresql_config)
        mock_connection = mock.MagicMock()
        mock_cursor = mock.MagicMock()

        connector.connection = mock_connection
        connector.cursor = mock_cursor

        with pytest.raises(ProcessingError, match="solo ejecuta consultas de lectura"):
            connector.execute_query("INSERT INTO users VALUES (1, 'test')")

        mock_cursor.execute.assert_not_called()
        mock_connection.commit.assert_not_called()

    def test_execute_query_rollback_on_error(self, postgresql_config):
        """Debe hacer rollback en caso de error."""
        connector = DatabaseConnector(postgresql_config)
        mock_connection = mock.MagicMock()
        mock_cursor = mock.MagicMock()
        mock_cursor.execute.side_effect = Exception("DB Error")

        connector.connection = mock_connection
        connector.cursor = mock_cursor

        with pytest.raises(ProcessingError) as exc_info:
            connector.execute_query("SELECT * FROM users")

        mock_connection.rollback.assert_called_once()
        assert "consulta" in str(exc_info.value).lower()
        assert "DB Error" in str(exc_info.value)
        assert isinstance(exc_info.value.__cause__, Exception)


class TestPostgreSQLConnector:
    """Tests para PostgreSQLConnector."""

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    def test_connect_success(self, mock_pgsql, postgresql_config):
        """Debe conectar exitosamente a PostgreSQL."""
        mock_connection = mock.MagicMock()
        mock_pgsql.connect.return_value = mock_connection

        connector = PostgreSQLConnector(postgresql_config)
        result = connector.connect()

        mock_pgsql.connect.assert_called_once_with(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="postgres",
            password="password123",
        )
        assert result == mock_connection
        assert connector.connection == mock_connection

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    def test_connect_uses_default_port(self, mock_pgsql, postgresql_config):
        """Debe usar puerto por defecto si no está en config."""
        del postgresql_config["port"]
        mock_connection = mock.MagicMock()
        mock_pgsql.connect.return_value = mock_connection

        connector = PostgreSQLConnector(postgresql_config)
        connector.connect()

        # Verificar que usa puerto 5432 por defecto
        call_kwargs = mock_pgsql.connect.call_args[1]
        assert call_kwargs["port"] == 5432

    # Sin el error del import: el driver no está instalado (con el error real, en un
    # runner sin la biblioteca del sistema el mensaje diría que no carga)
    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_IMPORT_ERROR", None)
    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", False)
    def test_connect_raises_import_error(self, postgresql_config):
        """Debe lanzar ImportError si psycopg2 no está disponible."""
        connector = PostgreSQLConnector(postgresql_config)

        with pytest.raises(ImportError) as exc_info:
            connector.connect()

        assert "psycopg2" in str(exc_info.value).lower()
        assert "pip install" in str(exc_info.value).lower()

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql_errors", DriverError)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    def test_connect_raises_on_connection_error(self, mock_pgsql, postgresql_config):
        """Debe manejar errores de conexión."""
        mock_pgsql.connect.side_effect = DriverError("Connection refused")

        connector = PostgreSQLConnector(postgresql_config)

        with pytest.raises(ConnectionFailed) as exc_info:
            connector.connect()

        assert "no se pudo conectar a postgresql" in str(exc_info.value).lower()
        assert isinstance(exc_info.value.__cause__, DriverError)


class TestMySQLConnector:
    """Tests para MySQLConnector."""

    @mock.patch("scavengr.infrastructure.database.connector.MYSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mysql")
    def test_connect_success(self, mock_mysql, mysql_config):
        """Debe conectar exitosamente a MySQL."""
        mock_connection = mock.MagicMock()
        mock_mysql.connect.return_value = mock_connection

        connector = MySQLConnector(mysql_config)
        result = connector.connect()

        mock_mysql.connect.assert_called_once_with(
            host="localhost",
            port=3306,
            database="test_db",
            user="root",
            password="password123",
        )
        assert result == mock_connection
        assert connector.connection == mock_connection

    @mock.patch("scavengr.infrastructure.database.connector.MYSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mysql")
    def test_connect_uses_default_port(self, mock_mysql, mysql_config):
        """Debe usar puerto por defecto si no está en config."""
        del mysql_config["port"]
        mock_connection = mock.MagicMock()
        mock_mysql.connect.return_value = mock_connection

        connector = MySQLConnector(mysql_config)
        connector.connect()

        # Verificar que usa puerto 3306 por defecto
        call_kwargs = mock_mysql.connect.call_args[1]
        assert call_kwargs["port"] == 3306

    # Sin el error del import: el driver no está instalado (con el error real, en un
    # runner sin la biblioteca del sistema el mensaje diría que no carga)
    @mock.patch("scavengr.infrastructure.database.connector.MYSQL_IMPORT_ERROR", None)
    @mock.patch("scavengr.infrastructure.database.connector.MYSQL_AVAILABLE", False)
    def test_connect_raises_import_error(self, mysql_config):
        """Debe lanzar ImportError si mysql-connector no está disponible."""
        connector = MySQLConnector(mysql_config)

        with pytest.raises(ImportError) as exc_info:
            connector.connect()

        assert "mysql-connector-python" in str(exc_info.value).lower()
        assert "pip install" in str(exc_info.value).lower()

    @mock.patch("scavengr.infrastructure.database.connector.MYSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mysql_errors", DriverError)
    @mock.patch("scavengr.infrastructure.database.connector.mysql")
    def test_connect_raises_on_connection_error(self, mock_mysql, mysql_config):
        """Debe manejar errores de conexión."""
        mock_mysql.connect.side_effect = DriverError("Access denied")

        connector = MySQLConnector(mysql_config)

        with pytest.raises(ConnectionFailed) as exc_info:
            connector.connect()

        assert "no se pudo conectar a mysql" in str(exc_info.value).lower()
        assert isinstance(exc_info.value.__cause__, DriverError)


class TestMSSQLConnector:
    """Tests para MSSQLConnector."""

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_connect_success(self, mock_mssql, mssql_config):
        """Debe conectar exitosamente a SQL Server."""
        mock_connection = mock.MagicMock()
        mock_mssql.connect.return_value = mock_connection

        connector = MSSQLConnector(mssql_config)
        result = connector.connect()

        expected_conn_str = (
            "DRIVER={ODBC Driver 17 for SQL Server};"
            "SERVER=localhost;"
            "DATABASE=test_db;"
            "UID=sa;"
            "PWD=Password123!;"
        )
        mock_mssql.connect.assert_called_once_with(expected_conn_str)
        assert result == mock_connection
        assert connector.connection == mock_connection

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_connect_uses_default_driver(self, mock_mssql, mssql_config):
        """Debe usar driver por defecto si no está en config."""
        del mssql_config["driver"]
        mock_connection = mock.MagicMock()
        mock_mssql.connect.return_value = mock_connection

        connector = MSSQLConnector(mssql_config)
        connector.connect()

        # Verificar que usa "SQL Server" como driver por defecto
        conn_str = mock_mssql.connect.call_args[0][0]
        assert "DRIVER={SQL Server}" in conn_str

    # Sin el error del import: el driver no está instalado (con el error real, en un
    # runner sin la biblioteca del sistema el mensaje diría que no carga)
    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_IMPORT_ERROR", None)
    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", False)
    def test_connect_raises_import_error(self, mssql_config):
        """Debe lanzar ImportError si pyodbc no está disponible."""
        connector = MSSQLConnector(mssql_config)

        with pytest.raises(ImportError) as exc_info:
            connector.connect()

        assert "pyodbc" in str(exc_info.value).lower()
        assert "pip install" in str(exc_info.value).lower()

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql_errors", DriverError)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_connect_raises_on_connection_error(self, mock_mssql, mssql_config):
        """Debe manejar errores de conexión."""
        mock_mssql.connect.side_effect = DriverError("Login failed")

        connector = MSSQLConnector(mssql_config)

        with pytest.raises(ConnectionFailed) as exc_info:
            connector.connect()

        assert "no se pudo conectar a sql server" in str(exc_info.value).lower()
        assert isinstance(exc_info.value.__cause__, DriverError)

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_driver_odbc_no_instalado_dice_cuales_hay(self, mock_mssql, mssql_config):
        """[N32] Si el driver ODBC pedido no está instalado, el error lo dice, nombra
        los que hay y remite a `scavengr info`, en lugar del IM002 crudo del driver."""
        mssql_config["driver"] = "ODBC Driver 18 for SQL Server"
        mock_mssql.drivers.return_value = [
            "SQL Server",
            "Microsoft Excel Driver (*.xls)",
            "ODBC Driver 17 for SQL Server",
        ]

        with pytest.raises(ConnectionFailed) as exc_info:
            MSSQLConnector(mssql_config).connect()

        mensaje = str(exc_info.value)
        assert "ODBC Driver 18 for SQL Server" in mensaje
        assert "no está instalado" in mensaje
        assert "SQL Server, ODBC Driver 17 for SQL Server" in mensaje
        assert "Excel" not in mensaje
        assert "scavengr info" in mensaje
        mock_mssql.connect.assert_not_called()

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_ningun_driver_odbc_instalado(self, mock_mssql, mssql_config):
        mock_mssql.drivers.return_value = ["Microsoft Access Driver (*.mdb)"]

        with pytest.raises(ConnectionFailed) as exc_info:
            MSSQLConnector(mssql_config).connect()

        assert "ningún driver ODBC" in str(exc_info.value)
        mock_mssql.connect.assert_not_called()

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_driver_instalado_conecta(self, mock_mssql, mssql_config):
        mock_mssql.drivers.return_value = ["ODBC Driver 17 for SQL Server"]

        MSSQLConnector(mssql_config).connect()

        mock_mssql.connect.assert_called_once()

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_connect_validates_connection(self, mock_mssql, mssql_config):
        """Debe validar que la conexión se estableció."""
        # Simular conexión None (fallo silencioso)
        mock_mssql.connect.return_value = None

        connector = MSSQLConnector(mssql_config)

        with pytest.raises(ConnectionFailed) as exc_info:
            connector.connect()

        assert "no se pudo establecer" in str(exc_info.value).lower()

    def test_connection_failed_es_scavengr_error(self):
        """La CLI captura ScavengrError; los fallos de conexión deben entrar ahí."""
        assert issubclass(ConnectionFailed, ScavengrError)


class TestPuertoYDriver:
    """[C1] El puerto y el driver salen de la configuración normalizada (`port`,
    `driver`)."""

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    def test_postgresql_usa_port(self, mock_pgsql, postgresql_config):
        postgresql_config["port"] = 5433
        PostgreSQLConnector(postgresql_config).connect()
        assert mock_pgsql.connect.call_args[1]["port"] == 5433

    @mock.patch("scavengr.infrastructure.database.connector.MYSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mysql")
    def test_mysql_usa_port(self, mock_mysql, mysql_config):
        mysql_config["port"] = 3307
        MySQLConnector(mysql_config).connect()
        assert mock_mysql.connect.call_args[1]["port"] == 3307

    @pytest.mark.parametrize("motor", ["postgresql", "mysql"])
    def test_port_none_usa_el_de_defecto(self, motor, postgresql_config, mysql_config):
        """EnvConfigManager deja `port=None` si no hay DB_PORT."""
        config, conector, modulo, defecto = {
            "postgresql": (postgresql_config, PostgreSQLConnector, "pgsql", 5432),
            "mysql": (mysql_config, MySQLConnector, "mysql", 3306),
        }[motor]
        config["port"] = None
        base = "scavengr.infrastructure.database.connector"
        with (
            mock.patch(f"{base}.{modulo}") as driver,
            mock.patch(f"{base}.PGSQL_AVAILABLE", True),
            mock.patch(f"{base}.MYSQL_AVAILABLE", True),
        ):
            conector(config).connect()
        assert driver.connect.call_args[1]["port"] == defecto

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_mssql_usa_port_y_driver(self, mock_mssql, mssql_config):
        mssql_config["port"] = 14333
        mssql_config["driver"] = "ODBC Driver 18 for SQL Server"
        MSSQLConnector(mssql_config).connect()
        conn_str = mock_mssql.connect.call_args[0][0]
        assert "SERVER=localhost,14333;" in conn_str
        assert "DRIVER={ODBC Driver 18 for SQL Server};" in conn_str

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_mssql_sin_port_ni_driver(self, mock_mssql, mssql_config):
        """Sin puerto, el host va solo (sirve para instancias con nombre)."""
        mssql_config["port"] = None
        mssql_config["driver"] = None
        MSSQLConnector(mssql_config).connect()
        conn_str = mock_mssql.connect.call_args[0][0]
        assert "SERVER=localhost;" in conn_str
        assert "DRIVER={SQL Server};" in conn_str

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    def test_clave_db_port_vieja_avisa(self, mock_pgsql, postgresql_config):
        """Quien pasaba `DB_PORT` directo sigue funcionando, con DeprecationWarning."""
        del postgresql_config["port"]
        postgresql_config["DB_PORT"] = 5433
        with pytest.warns(DeprecationWarning, match="DB_PORT"):
            PostgreSQLConnector(postgresql_config).connect()
        assert mock_pgsql.connect.call_args[1]["port"] == 5433

    @mock.patch("scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_clave_db_driver_vieja_avisa(self, mock_mssql, mssql_config):
        del mssql_config["driver"]
        mssql_config["DB_DRIVER"] = "ODBC Driver 18 for SQL Server"
        with pytest.warns(DeprecationWarning, match="DB_DRIVER"):
            MSSQLConnector(mssql_config).connect()
        assert (
            "DRIVER={ODBC Driver 18 for SQL Server};"
            in mock_mssql.connect.call_args[0][0]
        )


class TestCadenaODBC:
    """[A6] Valores escapados en la cadena ODBC y cifrado configurable."""

    @staticmethod
    def _conn_str(mock_mssql, config):
        with mock.patch(
            "scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", True
        ):
            MSSQLConnector(config).connect()
        return mock_mssql.connect.call_args[0][0]

    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_password_con_punto_y_coma_va_entre_llaves(self, mock_mssql, mssql_config):
        mssql_config["password"] = "Lect0r!;x=1"
        assert "PWD={Lect0r!;x=1};" in self._conn_str(mock_mssql, mssql_config)

    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_llave_de_cierre_se_duplica(self, mock_mssql, mssql_config):
        mssql_config["password"] = "a}b;c"
        assert "PWD={a}}b;c};" in self._conn_str(mock_mssql, mssql_config)

    @pytest.mark.parametrize("campo, clave", [("user", "UID"), ("name", "DATABASE")])
    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_otros_valores_tambien_se_escapan(
        self, mock_mssql, mssql_config, campo, clave
    ):
        mssql_config[campo] = "x;Trusted_Connection=yes"
        conn_str = self._conn_str(mock_mssql, mssql_config)
        assert f"{clave}={{x;Trusted_Connection=yes}};" in conn_str
        assert ";Trusted_Connection=yes;" not in conn_str

    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_valores_simples_quedan_igual(self, mock_mssql, mssql_config):
        conn_str = self._conn_str(mock_mssql, mssql_config)
        assert "UID=sa;" in conn_str and "PWD=Password123!;" in conn_str

    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_encrypt_y_trust_salen_de_la_config(self, mock_mssql, mssql_config):
        mssql_config["encrypt"] = "yes"
        mssql_config["trust_server_certificate"] = "yes"
        conn_str = self._conn_str(mock_mssql, mssql_config)
        assert "Encrypt=yes;" in conn_str
        assert "TrustServerCertificate=yes;" in conn_str

    @mock.patch("scavengr.infrastructure.database.connector.mssql")
    def test_sin_encrypt_ni_trust_decide_el_driver(self, mock_mssql, mssql_config):
        conn_str = self._conn_str(mock_mssql, mssql_config)
        assert "Encrypt=" not in conn_str
        assert "TrustServerCertificate=" not in conn_str


class TestCreateConnector:
    """Tests para la función factory create_connector."""

    def test_create_postgresql_connector(self, postgresql_config):
        """Debe crear conector PostgreSQL."""
        connector = create_connector(postgresql_config)

        assert isinstance(connector, PostgreSQLConnector)
        assert connector.config == postgresql_config

    def test_create_mysql_connector(self, mysql_config):
        """Debe crear conector MySQL."""
        connector = create_connector(mysql_config)

        assert isinstance(connector, MySQLConnector)
        assert connector.config == mysql_config

    def test_create_mssql_connector(self, mssql_config):
        """Debe crear conector MSSQL."""
        connector = create_connector(mssql_config)

        assert isinstance(connector, MSSQLConnector)
        assert connector.config == mssql_config

    def test_create_connector_case_insensitive(self):
        """Debe ser case-insensitive al crear conectores."""
        config_lower = {"type": "postgresql", "host": "localhost"}
        config_mixed = {"type": "PostgreSQL", "host": "localhost"}

        connector1 = create_connector(config_lower)
        connector2 = create_connector(config_mixed)

        assert isinstance(connector1, PostgreSQLConnector)
        assert isinstance(connector2, PostgreSQLConnector)

    def test_create_connector_unsupported_type(self):
        """Debe lanzar ValueError para tipo no soportado."""
        config = {"type": "oracle", "host": "localhost"}

        with pytest.raises(ValueError) as exc_info:
            create_connector(config)

        assert "no soportado" in str(exc_info.value).lower()
        assert "oracle" in str(exc_info.value).lower()

    def test_create_connector_missing_type(self):
        """Debe lanzar ValueError si falta tipo de BD."""
        config = {"host": "localhost"}

        with pytest.raises(ValueError) as exc_info:
            create_connector(config)

        assert "no soportado" in str(exc_info.value).lower()


# Obsoleto desde la 0.0.5 (N17); el aviso se comprueba en test_errores_silenciosos.py
@pytest.mark.filterwarnings("ignore:ConnectionManager est:DeprecationWarning")
class TestConnectionManager:
    """Tests para ConnectionManager."""

    @mock.patch("scavengr.infrastructure.database.connector.ConfigManager")
    def test_init_creates_instance(self, mock_config_manager):
        """Debe crear instancia de ConnectionManager."""
        manager = ConnectionManager()

        assert manager.connections == {}
        mock_config_manager.assert_called_once_with(None)

    @mock.patch("scavengr.infrastructure.database.connector.ConfigManager")
    def test_init_with_config_path(self, mock_config_manager):
        """Debe usar config_path especificado."""
        _ = ConnectionManager(config_path="/path/to/config.env")  # noqa: F841

        mock_config_manager.assert_called_once_with("/path/to/config.env")

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    @mock.patch("scavengr.infrastructure.database.connector.ConfigManager")
    def test_get_connection_creates_new(
        self, mock_config_manager, mock_pgsql, postgresql_config
    ):
        """Debe crear nueva conexión si no existe."""
        mock_connection = mock.MagicMock()
        mock_pgsql.connect.return_value = mock_connection

        mock_cm_instance = mock_config_manager.return_value
        mock_cm_instance.get_db_config.return_value = postgresql_config

        manager = ConnectionManager()
        result = manager.get_connection("main")

        mock_cm_instance.get_db_config.assert_called_once_with("main")
        assert result == mock_connection
        assert "main" in manager.connections

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    @mock.patch("scavengr.infrastructure.database.connector.ConfigManager")
    def test_get_connection_reuses_existing(
        self, mock_config_manager, mock_pgsql, postgresql_config
    ):
        """Debe reusar conexión existente si está activa."""
        mock_connection = mock.MagicMock()
        mock_pgsql.connect.return_value = mock_connection

        mock_cm_instance = mock_config_manager.return_value
        mock_cm_instance.get_db_config.return_value = postgresql_config

        manager = ConnectionManager()

        # Primera llamada - crea conexión
        result1 = manager.get_connection("main")

        # Segunda llamada - debe reusar
        result2 = manager.get_connection("main")

        # Debe llamar connect solo una vez
        assert mock_pgsql.connect.call_count == 1
        assert result1 == result2

    @mock.patch("scavengr.infrastructure.database.connector.ConfigManager")
    def test_close_connection_existing(self, mock_config_manager):
        """Debe cerrar conexión existente."""
        manager = ConnectionManager()
        mock_connector = mock.MagicMock()
        manager.connections["main"] = mock_connector

        result = manager.close_connection("main")

        mock_connector.close.assert_called_once()
        assert "main" not in manager.connections
        assert result is True

    @mock.patch("scavengr.infrastructure.database.connector.ConfigManager")
    def test_close_connection_non_existing(self, mock_config_manager):
        """Debe retornar False si la conexión no existe."""
        manager = ConnectionManager()

        result = manager.close_connection("non_existent")

        assert result is False

    @mock.patch("scavengr.infrastructure.database.connector.ConfigManager")
    def test_close_all_connections(self, mock_config_manager):
        """Debe cerrar todas las conexiones."""
        manager = ConnectionManager()
        mock_connector1 = mock.MagicMock()
        mock_connector2 = mock.MagicMock()
        manager.connections["conn1"] = mock_connector1
        manager.connections["conn2"] = mock_connector2

        manager.close_all_connections()

        mock_connector1.close.assert_called_once()
        mock_connector2.close.assert_called_once()
        assert manager.connections == {}


class TestSesionSoloLectura:
    """[N15] La sesión se abre en solo lectura donde el motor lo permite."""

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    def test_postgresql(self, mock_pgsql, postgresql_config):
        connector = PostgreSQLConnector(postgresql_config)
        connector.connect()

        mock_pgsql.connect.return_value.set_session.assert_called_once_with(
            readonly=True
        )
        assert connector.read_only is True
        assert connector.session_warnings == []

    @mock.patch("scavengr.infrastructure.database.connector.MYSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.mysql")
    def test_mysql(self, mock_mysql, mysql_config):
        connector = MySQLConnector(mysql_config)
        connector.connect()

        cursor = mock_mysql.connect.return_value.cursor.return_value
        cursor.execute.assert_called_once_with("SET SESSION TRANSACTION READ ONLY")
        assert connector.read_only is True
        assert connector.session_warnings == []

    @mock.patch("scavengr.infrastructure.database.connector.PGSQL_AVAILABLE", True)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql_errors", DriverError)
    @mock.patch("scavengr.infrastructure.database.connector.pgsql")
    def test_si_no_se_puede_queda_un_aviso(self, mock_pgsql, postgresql_config):
        """Si el servidor no acepta el modo, la extracción sigue pero no en silencio."""
        mock_pgsql.connect.return_value.set_session.side_effect = DriverError(
            "no soportado"
        )

        connector = PostgreSQLConnector(postgresql_config)
        connector.connect()

        assert connector.read_only is False
        assert len(connector.session_warnings) == 1
        assert "solo lectura" in connector.session_warnings[0]

    def test_mssql_sin_aviso_de_sesion(self, mssql_config):
        """SQL Server no tiene sesión de solo lectura; el aviso lo da el escáner."""
        connector = MSSQLConnector(mssql_config)
        assert connector.session_warnings == []
        assert connector.read_only is False


class TestDriverQueNoCarga:
    """El driver instalado sin su biblioteca del sistema (pyodbc sin unixODBC) no es
    un driver que falta: pedir ``pip install`` sería falso."""

    SIN_LIBODBC = ImportError(
        "dlopen(/x/pyodbc.so, 0x0002): Library not loaded: "
        "/opt/homebrew/opt/unixodbc/lib/libodbc.2.dylib\n  Referenced from: /x",
        name="pyodbc",
    )

    def test_mssql_instalado_sin_unixodbc(self):
        from scavengr.utils.exceptions import MissingDependency

        with (
            mock.patch(
                "scavengr.infrastructure.database.connector.MSSQL_AVAILABLE", False
            ),
            mock.patch(
                "scavengr.infrastructure.database.connector.MSSQL_IMPORT_ERROR",
                self.SIN_LIBODBC,
            ),
            pytest.raises(MissingDependency) as exc,
        ):
            MSSQLConnector({"type": "mssql", "host": "h", "name": "d"}).connect()
        mensaje = str(exc.value)
        assert "instalado, pero no carga" in mensaje
        assert "libodbc.2.dylib Referenced from" in mensaje
        assert "unixODBC" in mensaje and "pip install" not in mensaje

    def test_driver_que_no_esta_instalado(self):
        from scavengr.infrastructure.database.connector import driver_unavailable

        error = ModuleNotFoundError("No module named 'psycopg2'", name="psycopg2")
        mensaje = str(driver_unavailable("postgresql", error))
        assert mensaje.startswith("Falta el driver de PostgreSQL (psycopg2)")
        assert 'pip install "scavengr[postgres]"' in mensaje

    def test_falta_un_modulo_del_que_depende(self):
        from scavengr.infrastructure.database.connector import driver_unavailable

        error = ModuleNotFoundError("No module named 'otro'", name="otro")
        mensaje = str(driver_unavailable("mysql", error))
        assert mensaje == (
            "El driver de MySQL/MariaDB está instalado, pero no carga: "
            "falta el módulo otro"
        )
