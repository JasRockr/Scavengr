"""El ``Engine`` de SQLAlchemy a partir de la configuración de Scavengr.

La URL se arma por partes con ``URL.create``: ``str(url)`` muestra ``***`` en lugar de
la contraseña y el dialecto de SQL Server la escapa en la cadena ODBC (A6). Nunca se
usa ``odbc_connect``, que lleva la cadena completa con ``PWD`` y ``str(url)`` la
mostraría (F2).

PostgreSQL y MySQL/MariaDB abren cada sesión en solo lectura con el evento
``connect``: una escritura falla aunque el usuario pueda escribir (N15). SQL Server no
tiene sesión de solo lectura; :func:`scavengr.infrastructure.source.scan` avisa si el
usuario puede escribir.
"""

import importlib
import logging
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from scavengr.infrastructure.database.connector import _require_odbc_driver
from scavengr.utils.constants import DatabaseDefaults
from scavengr.utils.exceptions import MissingDependency, UnsupportedSource

logger = logging.getLogger(__name__)

# Claves en ``connection.info``: si la sesión quedó en solo lectura y, si no, por qué
READ_ONLY_KEY = "scavengr_read_only"
READ_ONLY_WARNING_KEY = "scavengr_read_only_warning"

# Motor de Scavengr → (dialecto+driver, módulo del driver, extra, puerto por defecto)
_DRIVERS: dict[str, tuple[str, str, str, int | None]] = {
    "postgresql": (
        "postgresql+psycopg2",
        "psycopg2",
        "postgres",
        DatabaseDefaults.POSTGRESQL_PORT,
    ),
    "mysql": (
        "mysql+mysqlconnector",
        "mysql.connector",
        "mysql",
        DatabaseDefaults.MYSQL_PORT,
    ),
    # Sin puerto, el host va solo: así funcionan las instancias con nombre
    "mssql": ("mssql+pyodbc", "pyodbc", "mssql", None),
}
_NOMBRES = {
    "postgresql": "PostgreSQL (psycopg2)",
    "mysql": "MySQL/MariaDB (mysql-connector-python)",
    "mssql": "SQL Server (pyodbc)",
}


def _engine_type(config: dict[str, Any]) -> str:
    engine_type = str(config.get("type", "")).lower()
    if engine_type not in _DRIVERS:
        raise UnsupportedSource(
            f"Tipo de base de datos no soportado: {config.get('type')}"
        )
    return engine_type


def build_url(config: dict[str, Any]) -> URL:
    """La URL de SQLAlchemy, armada por partes.

    Args:
        config: Configuración normalizada (la de ``EnvConfigManager.get_db_config()``).

    Returns:
        URL: Con la contraseña como parte, nunca dentro de la query.

    Raises:
        UnsupportedSource: Si el motor no es PostgreSQL, MySQL ni SQL Server.
    """
    engine_type = _engine_type(config)
    drivername, _module, _extra, default_port = _DRIVERS[engine_type]
    port = config.get("port") or default_port
    query: dict[str, str] = {}
    if engine_type == "mssql":
        query["driver"] = str(config.get("driver") or DatabaseDefaults.MSSQL_DRIVER)
        # Sin valor, decide el driver (ODBC 18 cifra por defecto; el 17 no)
        for key, attribute in (
            ("encrypt", "Encrypt"),
            ("trust_server_certificate", "TrustServerCertificate"),
        ):
            if config.get(key) is not None:
                query[attribute] = str(config[key])
    return URL.create(
        drivername,
        username=config.get("user"),
        password=config.get("password"),
        host=config.get("host"),
        port=int(port) if port else None,
        database=config.get("name"),
        query=query,
    )


def _read_only_failed(record: Any, error: Exception) -> None:
    record.info[READ_ONLY_KEY] = False
    record.info[READ_ONLY_WARNING_KEY] = (
        f"No se pudo abrir la sesión en modo de solo lectura ({error}). Scavengr "
        "solo ejecuta consultas de lectura sobre el catálogo y no modifica datos; "
        "aun así, usa un usuario sin permisos de escritura."
    )


def _read_only_postgresql(dbapi_connection: Any, record: Any) -> None:
    """Evento ``connect``: la sesión de PostgreSQL, en solo lectura."""
    try:
        dbapi_connection.set_session(readonly=True)
        record.info[READ_ONLY_KEY] = True
    except Exception as e:
        _read_only_failed(record, e)


def _read_only_mysql(dbapi_connection: Any, record: Any) -> None:
    """Evento ``connect``: la sesión de MySQL/MariaDB, en solo lectura."""
    try:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
        finally:
            cursor.close()
        record.info[READ_ONLY_KEY] = True
    except Exception as e:
        _read_only_failed(record, e)


def _no_read_only(_dbapi_connection: Any, record: Any) -> None:
    """Evento ``connect`` de SQL Server: no hay sesión de solo lectura."""
    record.info[READ_ONLY_KEY] = False


_READ_ONLY = {
    "postgresql": _read_only_postgresql,
    "mysql": _read_only_mysql,
    "mssql": _no_read_only,
}


def create_engine_from_config(config: dict[str, Any]) -> Engine:
    """Un ``Engine`` de solo lectura para escanear la base de la configuración.

    No conecta todavía: la conexión se abre al escanear. Sin pool (cada escaneo abre
    y cierra su conexión) y con ``hide_parameters``, para que un error no muestre los
    parámetros de una consulta.

    Args:
        config: Configuración normalizada (la de ``EnvConfigManager.get_db_config()``).

    Returns:
        Engine: Listo para :func:`scavengr.infrastructure.source.scan`.

    Raises:
        UnsupportedSource: Si el motor no es PostgreSQL, MySQL ni SQL Server.
        MissingDependency: Si falta el driver de Python del motor.
        ConnectionFailed: Si falta el driver ODBC pedido (SQL Server).
    """
    engine_type = _engine_type(config)
    _drivername, module, extra, _port = _DRIVERS[engine_type]
    try:
        importlib.import_module(module)
    except ModuleNotFoundError as e:
        if e.name not in (module, module.split(".")[0]):
            raise MissingDependency(
                f"El driver de {_NOMBRES[engine_type]} está instalado, pero no "
                f"carga: falta el módulo {e.name}"
            ) from e
        raise MissingDependency(
            f"Falta el driver de {_NOMBRES[engine_type]}. Instálalo con: "
            f'pip install "scavengr[{extra}]"; scavengr info da la orden según cómo '
            "instalaste Scavengr"
        ) from e
    except ImportError as e:
        # El paquete está, pero le falta una biblioteca del sistema (unixODBC en
        # pyodbc). En una línea: en macOS el error de dlopen trae varias
        detail = " ".join(str(e).split())
        hint = (
            " (instala unixODBC y el driver ODBC de Microsoft: "
            "https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server)"
            if engine_type == "mssql"
            else ""
        )
        raise MissingDependency(
            f"El driver de {_NOMBRES[engine_type]} está instalado, pero no carga: "
            f"{detail}{hint}"
        ) from e
    if engine_type == "mssql":
        # El mensaje de pyodbc para un driver que no existe (IM002) no dice qué falta
        _require_odbc_driver(str(build_url(config).query["driver"]))

    engine = create_engine(build_url(config), poolclass=NullPool, hide_parameters=True)
    event.listen(engine, "connect", _READ_ONLY[engine_type])
    logger.debug("Engine creado: %s", engine.url.render_as_string(hide_password=True))
    return engine
