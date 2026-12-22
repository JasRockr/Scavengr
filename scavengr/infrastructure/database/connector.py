"""scavengr.infrastructure.database.connector
=============================================

Conectores de bases de datos para Scavengr.
Proporciona una interfaz unificada para conectar con diferentes motores de bases de
datos.

Author: Json Rivera
"""

import logging
import re
import warnings
from typing import Any

# Importar conectores de bases de datos. Si falta un driver, el módulo queda en None y
# la
# tupla de errores vacía, para que los nombres existan siempre (connect() lo valida
# antes).
# `unused-ignore`: según el driver instalado traiga tipos o no, el ignore hace falta o
# sobra.
try:
    import mysql.connector as mysql
    from mysql.connector import Error as mysql_errors

    MYSQL_AVAILABLE = True
    MYSQL_IMPORT_ERROR: ImportError | None = None
except ImportError as _error:
    MYSQL_IMPORT_ERROR = _error
    mysql = None  # type: ignore[assignment,unused-ignore]
    mysql_errors = ()  # type: ignore[assignment,misc,unused-ignore]
    MYSQL_AVAILABLE = False

try:
    import psycopg2 as pgsql
    from psycopg2 import Error as pgsql_errors

    PGSQL_AVAILABLE = True
    PGSQL_IMPORT_ERROR: ImportError | None = None
except ImportError as _error:
    PGSQL_IMPORT_ERROR = _error
    pgsql = None  # type: ignore[assignment,unused-ignore]
    pgsql_errors = ()  # type: ignore[assignment,misc,unused-ignore]
    PGSQL_AVAILABLE = False

try:
    import pyodbc as mssql
    from pyodbc import Error as mssql_errors

    MSSQL_AVAILABLE = True
    MSSQL_IMPORT_ERROR: ImportError | None = None
except ImportError as _error:
    MSSQL_IMPORT_ERROR = _error
    mssql = None  # type: ignore[assignment,unused-ignore]
    mssql_errors = ()  # type: ignore[assignment,misc,unused-ignore]
    MSSQL_AVAILABLE = False

from scavengr.config.config_manager import ConfigManager
from scavengr.utils.constants import DatabaseDefaults
from scavengr.utils.exceptions import (
    ConnectionFailed,
    MissingDependency,
    ProcessingError,
    UnsupportedSource,
)

logger = logging.getLogger(__name__)


# Motor → (nombre para el usuario, módulo, paquete de PyPI, extra de Scavengr)
_DRIVERS = {
    "postgresql": ("PostgreSQL", "psycopg2", "psycopg2", "postgres"),
    "mysql": ("MySQL/MariaDB", "mysql.connector", "mysql-connector-python", "mysql"),
    "mssql": ("SQL Server", "pyodbc", "pyodbc", "mssql"),
}
_ODBC_HINT = (
    " (instala unixODBC y el driver ODBC de Microsoft: "
    "https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server)"
)


def driver_unavailable(
    engine_type: str, error: ImportError | None
) -> MissingDependency:
    """El error para un driver de Python que no se pudo importar, según por qué.

    Si el paquete no está instalado, dice cómo instalarlo. Si está pero no carga
    (pyodbc sin unixODBC, por ejemplo), lo dice con el error en una línea: pedir
    ``pip install`` sería falso.

    Args:
        engine_type: ``postgresql``, ``mysql`` o ``mssql``.
        error: El ``ImportError`` del import; None si solo se sabe que falta.

    Returns:
        MissingDependency: Para lanzar.
    """
    label, module, package, extra = _DRIVERS[engine_type]
    if error is None or (
        isinstance(error, ModuleNotFoundError)
        and error.name in (module, module.split(".")[0])
    ):
        return MissingDependency(
            f"Falta el driver de {label} ({package}). Instálalo con: "
            f'pip install "scavengr[{extra}]"; scavengr info da la orden según cómo '
            "instalaste Scavengr"
        )
    if isinstance(error, ModuleNotFoundError):
        return MissingDependency(
            f"El driver de {label} está instalado, pero no carga: falta el módulo "
            f"{error.name}"
        )
    # Le falta una biblioteca del sistema. En una línea: en macOS el error de dlopen
    # trae varias
    detail = " ".join(str(error).split())
    hint = _ODBC_HINT if engine_type == "mssql" else ""
    return MissingDependency(
        f"El driver de {label} está instalado, pero no carga: {detail}{hint}"
    )


def _config_value(
    config: dict[str, Any], key: str, legacy_key: str, default: Any
) -> Any:
    """Lee una opción de la configuración normalizada (la que arma EnvConfigManager).

    Acepta todavía la clave vieja (`DB_PORT`, `DB_DRIVER`) para quien construía el
    diccionario a mano, con un DeprecationWarning.
    """
    value = config.get(key)
    if value is None and config.get(legacy_key) is not None:
        warnings.warn(
            f"La clave '{legacy_key}' en la configuración del conector está obsoleta; "
            f"usa '{key}'.",
            DeprecationWarning,
            stacklevel=3,
        )
        value = config[legacy_key]
    return default if value is None else value


# Espacios y comentarios SQL al inicio de una consulta
_LEADING = re.compile(r"\A(?:\s+|--[^\n]*(?:\n|\Z)|/\*.*?\*/)*", re.S)


def _is_read_query(query: str) -> bool:
    """True si la consulta empieza por ``SELECT``, sin contar espacios ni
    comentarios."""
    return re.match(r"SELECT\b", _LEADING.sub("", query, count=1), re.I) is not None


def _odbc_value(value: Any) -> str:
    """Escapa un valor para la cadena de conexión ODBC.

    Si el valor trae `;`, `{`, `}`, `=` o espacios en los extremos, va entre llaves con
    cada `}` duplicada. Sin esto, una contraseña como `abc;x=1` corta la cadena y un
    usuario como `x;Trusted_Connection=yes` añade atributos propios.
    """
    text = str(value)
    if any(c in text for c in ";{}=") or text != text.strip():
        return "{" + text.replace("}", "}}") + "}"
    return text


def _require_odbc_driver(driver: str) -> None:
    """Falla con un mensaje claro si el driver ODBC pedido no está instalado (N32).

    Sin esto, el error es el IM002 del administrador de ODBC ("Data source name not
    found…"), que no dice qué falta. Si pyodbc no devuelve una lista, se intenta
    conectar
    igual y decide el driver.
    """
    installed = mssql.drivers()
    if not isinstance(installed, (list, tuple)):
        return
    if driver in installed:
        return
    # Los de Access, Excel o texto no sirven para SQL Server: solo ensucian el mensaje
    sql_server = [name for name in installed if "SQL Server" in name]
    if not sql_server:
        raise ConnectionFailed(
            f"No hay ningún driver ODBC de SQL Server instalado y DB_DRIVER pide "
            f"«{driver}». Instala el ODBC Driver 18 for SQL Server de Microsoft; "
            "scavengr info muestra los drivers ODBC del equipo."
        )
    raise ConnectionFailed(
        f"El driver ODBC «{driver}» no está instalado. Los de SQL Server que hay: "
        f"{', '.join(sql_server)}. Revisa DB_DRIVER; scavengr info muestra los "
        "drivers ODBC del equipo."
    )


_DEPRECATED_SINCE = (
    "está obsoleto y se quitará en la 0.7: usa create_engine_from_config y scan "
    "de scavengr.infrastructure.source"
)


class DatabaseConnector:
    """
    Clase base para conectores de bases de datos.
    Proporciona una interfaz común para diferentes tipos de bases de datos.
    """

    # Los conectores de cada motor quedan obsoletos desde la 0.5 (avisan al crearse)
    _deprecated: bool = False

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Inicializa el conector base con la configuración.

        Args:
            config: Diccionario con la configuración de conexión
        """
        if self._deprecated:
            warnings.warn(
                f"{type(self).__name__} {_DEPRECATED_SINCE}.",
                DeprecationWarning,
                stacklevel=2,
            )
        self.config = config
        self.connection: Any | None = None
        self.cursor: Any | None = None
        # True si la sesión quedó en modo de solo lectura (lo impone el motor)
        self.read_only: bool = False
        # Avisos de seguridad de la sesión (por ejemplo, si no se pudo abrir en solo
        # lectura)
        self.session_warnings: list[str] = []

    def _read_only_failed(self, error: Exception) -> None:
        """Registra que la sesión no quedó en solo lectura, para avisarlo."""
        self.read_only = False
        self.session_warnings.append(
            f"No se pudo abrir la sesión en modo de solo lectura ({error}). Scavengr "
            "solo ejecuta consultas de lectura sobre el catálogo y no modifica datos; "
            "aun así, usa un usuario sin permisos de escritura."
        )

    def connect(self) -> Any | None:
        """
        Método abstracto para establecer la conexión.
        Debe ser implementado por las clases hijas.

        Raises:
            NotImplementedError: Esta clase base no implementa el método
        """
        raise NotImplementedError(
            "El método connect debe ser implementado por las clases hijas"
        )

    def close(self) -> None:
        """Cierra la conexión si está abierta.

        Un fallo al cerrar no se propaga: queda como aviso en el log y la conexión se
        da por liberada igualmente.
        """
        if self.connection:
            try:
                self.connection.close()
            except Exception as e:
                logger.warning("Error al cerrar la conexión: %s", e)
            finally:
                self.connection = None
                self.cursor = None

    def is_connected(self) -> bool:
        """
        Verifica si la conexión está establecida.

        Returns:
            bool: True si la conexión está activa
        """
        return self.connection is not None

    def execute_query(self, query: str, params: list[Any] | None = None) -> Any:
        """
        Ejecuta una consulta de lectura y devuelve sus filas.

        Solo acepta consultas que empiezan por ``SELECT`` (después de espacios y
        comentarios); cualquier otra se rechaza sin llegar al motor. Nunca confirma la
        transacción: ningún conector activa ``autocommit``, así que una escritura que
        se colara (un ``SELECT … INTO``) se revierte al cerrar la conexión.

        Args:
            query: Consulta SQL de lectura.
            params: Parámetros para la consulta (opcional).

        Returns:
            Las filas del resultado (``fetchall``).

        Raises:
            ProcessingError: Si la consulta no es de lectura, o si el motor la rechaza.
            ConnectionFailed: Si no hay una conexión establecida.
        """
        if not _is_read_query(query):
            first = query.strip().split(None, 1)[0] if query.strip() else "(vacía)"
            raise ProcessingError(
                "la consulta",
                f"Scavengr solo ejecuta consultas de lectura (SELECT); no se ejecutó "
                f"una que empieza por {first[:20]!r}",
            )

        if not self.connection:
            raise ConnectionFailed("No hay una conexión establecida")

        if not self.cursor:
            self.cursor = self.connection.cursor()

        try:
            if params:
                self.cursor.execute(query, params)
            else:
                self.cursor.execute(query)

            return self.cursor.fetchall()
        except Exception as e:
            self.connection.rollback()
            raise ProcessingError("la consulta", str(e)) from e


class MSSQLConnector(DatabaseConnector):
    """Conector específico para SQL Server.

    Obsoleto desde la 0.5; se quita en la 0.7. La extracción usa
    :func:`scavengr.infrastructure.source.create_engine_from_config`.
    """

    _deprecated = True

    def connect(self) -> Any | None:
        """
        Establece una conexión a SQL Server.

        Returns:
            Optional[Any]: Objeto de conexión a SQL Server

        Raises:
            MissingDependency: Si no está instalado el paquete pyodbc
            ConnectionFailed: Si hay un error al conectar
        """
        if not MSSQL_AVAILABLE:
            raise driver_unavailable("mssql", MSSQL_IMPORT_ERROR)

        try:
            driver = _config_value(
                self.config, "driver", "DB_DRIVER", DatabaseDefaults.MSSQL_DRIVER
            )
            _require_odbc_driver(str(driver))
            # Sin puerto, el host va solo: así funcionan las instancias con nombre
            # (host\SQLEXPRESS)
            port = _config_value(self.config, "port", "DB_PORT", None)
            server = f"{self.config['host']},{port}" if port else self.config["host"]

            driver_value = "{" + str(driver).replace("}", "}}") + "}"
            conn_str = (
                f"DRIVER={driver_value};"
                f"SERVER={_odbc_value(server)};"
                f"DATABASE={_odbc_value(self.config['name'])};"
                f"UID={_odbc_value(self.config['user'])};"
                f"PWD={_odbc_value(self.config['password'])};"
            )
            # Sin valor, decide el driver (ODBC 18 cifra por defecto; el 17 no)
            for key, attribute in (
                ("encrypt", "Encrypt"),
                ("trust_server_certificate", "TrustServerCertificate"),
            ):
                if self.config.get(key) is not None:
                    conn_str += f"{attribute}={_odbc_value(self.config[key])};"

            self.connection = mssql.connect(conn_str)

            # Validar la conexión
            if not self.connection:
                raise ConnectionFailed(
                    "No se pudo establecer la conexión a SQL Server."
                )

            return self.connection
        except mssql_errors as e:
            raise ConnectionFailed(f"No se pudo conectar a SQL Server: {e}") from e


class MySQLConnector(DatabaseConnector):
    """Conector específico para MySQL.

    Obsoleto desde la 0.5; se quita en la 0.7. La extracción usa
    :func:`scavengr.infrastructure.source.create_engine_from_config`.
    """

    _deprecated = True

    def connect(self) -> Any | None:
        """
        Establece una conexión a MySQL.

        Returns:
            Optional[Any]: Objeto de conexión a MySQL

        Raises:
            MissingDependency: Si no está instalado el paquete mysql-connector-python
            ConnectionFailed: Si hay un error al conectar
        """
        if not MYSQL_AVAILABLE:
            raise driver_unavailable("mysql", MYSQL_IMPORT_ERROR)

        try:
            port = _config_value(
                self.config, "port", "DB_PORT", DatabaseDefaults.MYSQL_PORT
            )

            self.connection = mysql.connect(
                host=self.config["host"],
                port=port,
                database=self.config["name"],
                user=self.config["user"],
                password=self.config["password"],
            )
        except mysql_errors as e:
            raise ConnectionFailed(f"No se pudo conectar a MySQL: {e}") from e

        # Sesión de solo lectura: cualquier escritura falla, aunque el usuario pueda
        # (N15)
        try:
            cursor = self.connection.cursor()
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.close()
            self.read_only = True
        except mysql_errors as e:
            self._read_only_failed(e)
        return self.connection


class PostgreSQLConnector(DatabaseConnector):
    """Conector específico para PostgreSQL.

    Obsoleto desde la 0.5; se quita en la 0.7. La extracción usa
    :func:`scavengr.infrastructure.source.create_engine_from_config`.
    """

    _deprecated = True

    def connect(self) -> Any | None:
        """
        Establece una conexión a PostgreSQL.

        Returns:
            Optional[Any]: Objeto de conexión a PostgreSQL

        Raises:
            MissingDependency: Si no está instalado el paquete psycopg2
            ConnectionFailed: Si hay un error al conectar
        """
        if not PGSQL_AVAILABLE:
            raise driver_unavailable("postgresql", PGSQL_IMPORT_ERROR)

        try:
            port = _config_value(
                self.config, "port", "DB_PORT", DatabaseDefaults.POSTGRESQL_PORT
            )

            self.connection = pgsql.connect(
                host=self.config["host"],
                port=port,
                dbname=self.config["name"],
                user=self.config["user"],
                password=self.config["password"],
            )
        except pgsql_errors as e:
            raise ConnectionFailed(f"No se pudo conectar a PostgreSQL: {e}") from e

        # Sesión de solo lectura: cualquier escritura falla, aunque el usuario pueda
        # (N15)
        try:
            self.connection.set_session(readonly=True)
            self.read_only = True
        except pgsql_errors as e:
            self._read_only_failed(e)
        return self.connection


def create_connector(config: dict[str, Any]) -> DatabaseConnector:
    """
    Fábrica de conectores - crea el conector apropiado según el tipo de base de datos.

    Obsoleta desde la 0.5; se quita en la 0.7. La extracción usa
    :func:`scavengr.infrastructure.source.create_engine_from_config` y
    :func:`scavengr.infrastructure.source.scan`.

    Args:
        config: Configuración normalizada de la conexión (la de
            ``EnvConfigManager.get_db_config()``); el motor sale de ``type``.

    Returns:
        DatabaseConnector: Instancia del conector apropiado

    Raises:
        UnsupportedSource: Si el tipo de base de datos no es soportado
    """
    warnings.warn(
        f"create_connector {_DEPRECATED_SINCE}.", DeprecationWarning, stacklevel=2
    )
    return _create_connector(config)


def _create_connector(config: dict[str, Any]) -> DatabaseConnector:
    """:func:`create_connector` sin el aviso, para quien ya avisó."""
    db_type = config.get("type", "").upper()
    connectors: dict[str, type[DatabaseConnector]] = {
        "MSSQL": MSSQLConnector,
        "MYSQL": MySQLConnector,
        "POSTGRESQL": PostgreSQLConnector,
    }
    if db_type not in connectors:
        raise UnsupportedSource(f"Tipo de base de datos no soportado: {db_type}")
    with warnings.catch_warnings():
        # Ya avisó quien llamó
        warnings.simplefilter("ignore", DeprecationWarning)
        return connectors[db_type](config)


class ConnectionManager:
    """
    Gestor de conexiones heredado de la interfaz anterior.

    Obsoleto: usa ``EnvConfigManager(...).get_db_config()`` y ``create_connector``.
    Se quitará tras dos versiones menores.
    """

    def __init__(self, config_path: str | None = None) -> None:
        """
        Inicializa el gestor de conexiones.

        Args:
            config_path: Ruta al archivo de configuración (opcional)
        """
        warnings.warn(
            "ConnectionManager está obsoleto y se quitará tras dos versiones menores: "
            "usa EnvConfigManager(...).get_db_config() y create_connector.",
            DeprecationWarning,
            stacklevel=2,
        )
        with warnings.catch_warnings():
            # El aviso de ConfigManager sobra: ya se avisó por ConnectionManager
            warnings.simplefilter("ignore", DeprecationWarning)
            self.config_manager = ConfigManager(config_path)
        self.connections: dict[str, DatabaseConnector] = {}

    def get_connection(self, connection_name: str) -> Any:
        """
        Obtiene una conexión a una base de datos específica.
        Si la conexión ya existe, la devuelve; si no, la crea.

        Args:
            connection_name: Nombre de la conexión en el archivo de configuración

        Returns:
            Any: Objeto de conexión a la base de datos

        Raises:
            ConfigError: Si la configuración falta o es inválida
            ConnectionFailed: Si hay un error al establecer la conexión
        """
        # Si ya existe una conexión activa con ese nombre, la devuelve
        if (
            connection_name in self.connections
            and self.connections[connection_name].is_connected()
        ):
            return self.connections[connection_name].connection

        # Obtiene la configuración y crea el conector
        db_config = self.config_manager.get_db_config(connection_name)
        connector = _create_connector(db_config)

        # Establece la conexión y la guarda
        connection = connector.connect()
        self.connections[connection_name] = connector

        return connection

    def close_connection(self, connection_name: str) -> bool:
        """
        Cierra una conexión específica.

        Args:
            connection_name: Nombre de la conexión a cerrar

        Returns:
            bool: True si la conexión se cerró correctamente
        """
        if connection_name in self.connections:
            self.connections[connection_name].close()
            del self.connections[connection_name]
            return True
        return False

    def close_all_connections(self) -> None:
        """Cierra todas las conexiones abiertas."""
        for connector in self.connections.values():
            connector.close()
        self.connections = {}
