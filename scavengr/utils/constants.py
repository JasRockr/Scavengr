"""scavengr.utils.constants
============================

Constantes compartidas para el proyecto Scavengr.
Define comandos CLI, formatos soportados y puertos por defecto.

Author: Json Rivera
"""

__all__ = ["Commands", "Formats", "DatabaseDefaults"]


class Commands:
    """Constantes para nombres de comandos CLI.

    Attributes:
        EXTRACT: Comando para extraer metadatos de BD.
        VALIDATE: Comando para validar archivos DBML.
        DICTIONARY: Comando para generar diccionarios de datos.
        REPORT: Comando para generar informes.
    """

    EXTRACT = "extract"
    VALIDATE = "validate"
    DICTIONARY = "dictionary"
    REPORT = "report"


class Formats:
    """Constantes para formatos de salida soportados.

    Attributes:
        CSV: Formato CSV (valores separados por comas).
        EXCEL: Formato Excel (.xlsx).
        JSON: Formato JSON.
        SUPPORTED: Lista de todos los formatos soportados.
    """

    CSV = "csv"
    EXCEL = "excel"
    JSON = "json"
    SUPPORTED = [CSV, EXCEL, JSON]


class DatabaseDefaults:
    """Constantes para puertos por defecto de bases de datos.

    Attributes:
        MYSQL_PORT: Puerto por defecto para MySQL/MariaDB (3306).
        POSTGRESQL_PORT: Puerto por defecto para PostgreSQL (5432).
        MSSQL_DRIVER: Driver ODBC por defecto para SQL Server.
    """

    MYSQL_PORT = 3306
    POSTGRESQL_PORT = 5432
    MSSQL_DRIVER = "SQL Server"
