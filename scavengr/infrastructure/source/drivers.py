"""Los drivers de Python de cada motor: qué falta y cómo instalarlo.

Hasta la 0.5.0 vivían con los conectores de la 0.0.5, que se quitaron (PR 1g).
"""

from __future__ import annotations

import importlib

from scavengr.utils.exceptions import ConnectionFailed, MissingDependency

__all__ = ["DRIVERS", "driver_unavailable", "require_odbc_driver"]

DRIVERS = {
    "postgresql": ("PostgreSQL", "psycopg2", "psycopg2", "postgres"),
    "mysql": ("MySQL/MariaDB", "mysql.connector", "mysql-connector-python", "mysql"),
    "mssql": ("SQL Server", "pyodbc", "pyodbc", "mssql"),
}
"""Motor → (nombre para el usuario, módulo, paquete de PyPI, extra de Scavengr)."""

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
    label, module, package, extra = DRIVERS[engine_type]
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


def require_odbc_driver(driver: str) -> None:
    """Falla con un mensaje claro si el driver ODBC pedido no está instalado (N32).

    Sin esto, el error es el IM002 del administrador de ODBC ("Data source name not
    found…"), que no dice qué falta. Si pyodbc no devuelve una lista, se intenta
    conectar igual y decide el driver.

    Raises:
        ConnectionFailed: Si no hay ningún driver de SQL Server o falta el pedido.
    """
    pyodbc = importlib.import_module("pyodbc")
    installed = pyodbc.drivers()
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
