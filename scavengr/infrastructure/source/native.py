"""Consultas propias de cada motor para lo que Inspector no da tal cual.

- El texto del motor (F9): tipo y valor por defecto de cada columna, como los escribe
  el motor (``character varying(100)``, ``int(11)``, ``varchar(20)`` sin
  ``COLLATE``), y el método de cada índice. Inspector devuelve tipos de SQLAlchemy
  y reescribe algunos valores por defecto (F10).
- Las particiones de PostgreSQL (F4) y las UNIQUE de SQL Server (F12), que Inspector
  no lee.
- Avisos de visibilidad y de seguridad, y lo que esta versión no extrae (F3, N15,
  N26): las mismas consultas de los escáneres de la 0.0.5, que corren sobre la
  conexión de SQLAlchemy con :class:`ConnectionQueries`, sin copiar su SQL.

Todas son de lectura: ``ConnectionQueries`` rechaza lo que no empieza por ``SELECT``.
"""

from collections import defaultdict
from typing import Any

from sqlalchemy import Connection
from sqlalchemy.exc import DBAPIError

from scavengr.infrastructure.database.base_scanner import MetadataScanner
from scavengr.infrastructure.database.connector import (
    DatabaseConnector,
    _is_read_query,
)
from scavengr.infrastructure.database.scanners import (
    MSSQL_TYPE_SQL,
    MSSQLScanner,
    MySQLScanner,
    PostgreSQLScanner,
)
from scavengr.utils.exceptions import ProcessingError

Key = tuple[str, str]
ColumnKey = tuple[str, str, str]

# (schema, relación, columna, tipo, default) de tablas, particiones y vistas
_COLUMNS_SQL = {
    "postgresql": """
        SELECT n.nspname, c.relname, a.attname,
               pg_catalog.format_type(a.atttypid, a.atttypmod),
               pg_catalog.pg_get_expr(d.adbin, d.adrelid)
        FROM pg_catalog.pg_attribute a
        JOIN pg_catalog.pg_class c ON a.attrelid = c.oid
        JOIN pg_catalog.pg_namespace n ON c.relnamespace = n.oid
        LEFT JOIN pg_catalog.pg_attrdef d
            ON (a.attrelid, a.attnum) = (d.adrelid, d.adnum)
        WHERE a.attnum > 0 AND NOT a.attisdropped
          AND c.relkind IN ('r', 'p', 'v')
          AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
        """,
    "mysql": """
        SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, COLUMN_DEFAULT
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
        """,
    # Solo se interpola la constante MSSQL_TYPE_SQL; bandit marca la primera línea
    "mssql": (
        "SELECT s.name, o.name, c.name,"  # nosec B608
        f"""
        {MSSQL_TYPE_SQL},
               OBJECT_DEFINITION(c.default_object_id)
        FROM sys.columns c WITH (NOLOCK)
        JOIN sys.objects o WITH (NOLOCK) ON c.object_id = o.object_id
        JOIN sys.schemas s WITH (NOLOCK) ON o.schema_id = s.schema_id
        JOIN sys.types ty WITH (NOLOCK) ON c.user_type_id = ty.user_type_id
        WHERE (o.type = 'U' OR (o.type = 'V' AND o.is_ms_shipped = 0))
          AND s.name NOT IN ('sys', 'INFORMATION_SCHEMA')
        """
    ),
}

# Particiones de PostgreSQL: (schema, partición, schema, tabla padre)
_PG_PARTITIONS_SQL = """
    SELECT cn.nspname, c.relname, pn.nspname, p.relname
    FROM pg_catalog.pg_inherits i
    JOIN pg_catalog.pg_class c ON c.oid = i.inhrelid
    JOIN pg_catalog.pg_namespace cn ON cn.oid = c.relnamespace
    JOIN pg_catalog.pg_class p ON p.oid = i.inhparent
    JOIN pg_catalog.pg_namespace pn ON pn.oid = p.relnamespace
    WHERE c.relispartition
    """

# Tablas padre particionadas de PostgreSQL: (schema, tabla)
_PG_PARTITIONED_SQL = """
    SELECT n.nspname, c.relname
    FROM pg_catalog.pg_class c
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind = 'p'
      AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
    """

# UNIQUE de SQL Server: (schema, tabla, restricción, columna), en orden (F12)
_MSSQL_UNIQUE_SQL = """
    SELECT s.name, t.name, kc.name, c.name
    FROM sys.key_constraints kc WITH (NOLOCK)
    JOIN sys.tables t WITH (NOLOCK) ON t.object_id = kc.parent_object_id
    JOIN sys.schemas s WITH (NOLOCK) ON s.schema_id = t.schema_id
    JOIN sys.index_columns ic WITH (NOLOCK)
        ON ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id
    JOIN sys.columns c WITH (NOLOCK)
        ON c.object_id = ic.object_id AND c.column_id = ic.column_id
    WHERE kc.type = 'UQ' AND ic.is_included_column = 0
    ORDER BY s.name, t.name, kc.name, ic.key_ordinal
    """

_SCANNERS: dict[str, type[MetadataScanner]] = {
    "postgresql": PostgreSQLScanner,
    "mysql": MySQLScanner,
    "mssql": MSSQLScanner,
}


class ConnectionQueries(DatabaseConnector):
    """``execute_query`` sobre una conexión de SQLAlchemy.

    Deja correr las consultas de los escáneres de la 0.0.5 sobre la conexión de la
    fuente nueva (la misma sesión de solo lectura), con la misma barrera: solo
    consultas que empiezan por ``SELECT``.

    Args:
        connection: Conexión abierta de SQLAlchemy.
    """

    def __init__(self, connection: Connection) -> None:
        super().__init__({})
        self._sa_connection = connection
        self.connection = connection

    def execute_query(self, query: str, params: list[Any] | None = None) -> Any:
        """Ejecuta una consulta de lectura y devuelve sus filas como tuplas.

        Raises:
            ProcessingError: Si la consulta no es de lectura o el motor la rechaza.
        """
        if not _is_read_query(query):
            first = query.strip().split(None, 1)[0] if query.strip() else "(vacía)"
            raise ProcessingError(
                "la consulta",
                f"Scavengr solo ejecuta consultas de lectura (SELECT); no se ejecutó "
                f"una que empieza por {first[:20]!r}",
            )
        try:
            result = self._sa_connection.exec_driver_sql(
                query, tuple(params) if params else None
            )
            return [tuple(row) for row in result.fetchall()]
        except DBAPIError as e:
            raise ProcessingError("la consulta", str(e.orig)) from e

    def close(self) -> None:
        """La conexión es de quien la abrió: aquí no se cierra."""


def scanner_for(engine_type: str, queries: ConnectionQueries) -> MetadataScanner:
    """El escáner de la 0.0.5 del motor, sobre la conexión de SQLAlchemy."""
    return _SCANNERS[engine_type](queries)


def _text(value: Any) -> str | None:
    """Texto, aunque el driver devuelva bytes (MySQL con algunas intercalaciones)."""
    if value is None:
        return None
    if isinstance(value, bytes | bytearray):
        return bytes(value).decode("utf-8")
    return str(value)


def column_texts(
    engine_type: str, queries: ConnectionQueries, *, mariadb: bool = False
) -> dict[ColumnKey, tuple[str, str | None]]:
    """El tipo y el valor por defecto de cada columna, como los escribe el motor.

    Args:
        engine_type: ``postgresql``, ``mysql`` o ``mssql``.
        queries: La conexión, con :class:`ConnectionQueries`.
        mariadb: True si el servidor es MariaDB: su ``COLUMN_DEFAULT`` da el texto
            ``NULL`` cuando la columna no tiene valor por defecto (F11).

    Returns:
        ``{(schema, relación, columna): (tipo, default)}``.
    """
    texts: dict[ColumnKey, tuple[str, str | None]] = {}
    for schema, table, column, type_, default in queries.execute_query(
        _COLUMNS_SQL[engine_type]
    ):
        default_text = _text(default)
        if mariadb and default_text == "NULL":
            default_text = None
        texts[(str(schema), str(table), str(column))] = (
            _text(type_) or "",
            default_text,
        )
    return texts


def index_methods(scanner: MetadataScanner) -> dict[tuple[str, str, str], str]:
    """El método de cada índice (``btree``, ``nonclustered``…), por
    ``(schema, tabla, índice)``."""
    return {
        (str(row[0]), str(row[1]), str(row[2])): str(row[3])
        for row in scanner.get_indexes()
        if row[3] is not None
    }


def postgresql_partitions(
    queries: ConnectionQueries,
) -> tuple[set[Key], dict[Key, str]]:
    """Las tablas padre particionadas y la tabla padre de cada partición (F4).

    Returns:
        ``(padres, {partición: "schema.padre"})``.
    """
    parents = {(str(s), str(t)) for s, t in queries.execute_query(_PG_PARTITIONED_SQL)}
    partition_of = {
        (str(s), str(t)): f"{ps}.{pt}"
        for s, t, ps, pt in queries.execute_query(_PG_PARTITIONS_SQL)
    }
    return parents, partition_of


def mssql_unique_constraints(
    queries: ConnectionQueries,
) -> dict[Key, list[tuple[str, list[str]]]]:
    """Las UNIQUE de SQL Server, con sus columnas en orden (F12).

    Returns:
        ``{(schema, tabla): [(nombre, columnas)]}``.
    """
    grouped: dict[Key, dict[str, list[str]]] = defaultdict(dict)
    for schema, table, name, column in queries.execute_query(_MSSQL_UNIQUE_SQL):
        grouped[(str(schema), str(table))].setdefault(str(name), []).append(str(column))
    return {key: list(value.items()) for key, value in grouped.items()}
