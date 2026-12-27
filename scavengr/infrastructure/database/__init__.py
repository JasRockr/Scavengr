"""scavengr.infrastructure.database
====================================

Los escáneres de cada motor: las consultas al catálogo del sistema que la fuente de
SQLAlchemy usa para lo que Inspector no da tal cual (tipo y valor por defecto como
los escribe el motor, avisos de visibilidad, objetos no extraídos, permisos).

Son internos de la fuente: para extraer, usa ``sg.scan``. Los conectores por motor,
``create_connector`` y ``create_scanner`` de la 0.0.5 se quitaron en la 0.5.0.
"""

from scavengr.infrastructure.database.base_scanner import MetadataScanner
from scavengr.infrastructure.database.connector import DatabaseConnector
from scavengr.infrastructure.database.scanners import (
    MSSQLScanner,
    MySQLScanner,
    PostgreSQLScanner,
)

__all__ = [
    "DatabaseConnector",
    "MetadataScanner",
    "MSSQLScanner",
    "MySQLScanner",
    "PostgreSQLScanner",
]
