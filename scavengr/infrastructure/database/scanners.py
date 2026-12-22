"""scavengr.infrastructure.database.scanners
=============================================

Implementaciones específicas de escáneres de metadatos para diferentes motores de bases
de datos.
Incluye SQL Server, MySQL y PostgreSQL.

Optimizaciones de Performance:
---------------------------------------

Los tres devuelven los índices con la misma forma:
(schema, table, index, type, is_unique, columns, is_expression).

**SQL Server (MSSQLScanner):**
- Agrega NOLOCK hints para lecturas no bloqueantes en todas las queries
- Filtra esquemas del sistema ('sys', 'INFORMATION_SCHEMA') temprano
- Optimiza get_table_statistics() para evitar duplicados usando index_id IN (0,1)
- Agrega schema_name en foreign keys para mejor identificación

**MySQL (MySQLScanner):**
- Índices leídos por columna desde STATISTICS y agrupados en Python
- Índices funcionales de MySQL 8 desde la columna EXPRESSION, si existe

**PostgreSQL (PostgreSQLScanner):**
- Índices por expresión con pg_get_indexdef(índice, columna, true)
- Usa NULLIF en max_length para manejar valores -1 correctamente
- Filtra pg_toast además de pg_catalog e information_schema

Author: Json Rivera
"""

import warnings
from typing import Any

from scavengr.catalog import CatalogWarning
from scavengr.infrastructure.database.base_scanner import (
    MetadataScanner,
    group_index_rows,
)
from scavengr.infrastructure.database.connector import (
    MSSQLConnector,
    MySQLConnector,
    PostgreSQLConnector,
)
from scavengr.utils.constants import PostgreSQLOIDs
from scavengr.utils.exceptions import UnsupportedSource

# El tipo de una columna de SQL Server, completo como en el DDL (N18): lo usan el
# escáner y la fuente con SQLAlchemy (F9). Alias: c = sys.columns, ty = sys.types
MSSQL_TYPE_SQL = """
            CASE
                WHEN ty.is_user_defined = 1 THEN ty.name
                WHEN ty.name IN ('varchar', 'char', 'varbinary', 'binary')
                    THEN ty.name + '(' + CASE WHEN c.max_length = -1 THEN 'max'
                        ELSE CAST(c.max_length AS varchar(10)) END + ')'
                WHEN ty.name IN ('nvarchar', 'nchar')
                    THEN ty.name + '(' + CASE WHEN c.max_length = -1 THEN 'max'
                        ELSE CAST(c.max_length / 2 AS varchar(10)) END + ')'
                WHEN ty.name IN ('decimal', 'numeric')
                    THEN ty.name + '(' + CAST(c.precision AS varchar(10)) + ','
                        + CAST(c.scale AS varchar(10)) + ')'
                WHEN ty.name IN ('datetime2', 'time', 'datetimeoffset')
                    THEN ty.name + '(' + CAST(c.scale AS varchar(10)) + ')'
                ELSE ty.name
            END
"""


class MSSQLScanner(MetadataScanner):
    """Escáner de metadatos específico para SQL Server."""

    def get_columns(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de columnas en SQL Server.

        El tipo sale completo, como en el DDL: ``varchar(255)``, ``nvarchar(max)``,
        ``decimal(12,2)``, ``datetime2(3)`` (N18). ``max_length`` de los tipos
        ``n...`` va en bytes; la longitud del tipo, en caracteres.

        Returns:
            List[Tuple[Any, ...]]: Lista de columnas con sus propiedades
        """
        # El f-string solo interpola la constante MSSQL_TYPE_SQL
        query = f"""
        SELECT
            s.name AS schema_name,
            t.name AS table_name,
            c.name AS column_name,
            {MSSQL_TYPE_SQL} AS data_type,
            CASE WHEN ty.name IN ('varchar', 'nvarchar', 'char', 'nchar')
                THEN c.max_length
                ELSE NULL
            END AS max_length,
            CASE WHEN ty.name IN ('decimal', 'numeric')
                THEN c.precision
                ELSE NULL
            END AS precision,
            CASE WHEN c.is_nullable = 1 THEN 'YES' ELSE 'NO' END AS is_nullable,
            OBJECT_DEFINITION(c.default_object_id) AS default_value
        FROM
            sys.columns c WITH (NOLOCK)
        JOIN
            sys.tables t WITH (NOLOCK) ON c.object_id = t.object_id
        JOIN
            sys.schemas s WITH (NOLOCK) ON t.schema_id = s.schema_id
        JOIN
            sys.types ty WITH (NOLOCK) ON c.user_type_id = ty.user_type_id
        WHERE
            s.name NOT IN ('sys', 'INFORMATION_SCHEMA')
        ORDER BY
            s.name, t.name, c.column_id
        """  # nosec B608
        return self._execute_query(query)

    def get_visibility_issues(self) -> list[CatalogWarning]:
        """
        Avisa de lo que el usuario no puede ver en SQL Server.

        Sin el permiso ``VIEW DEFINITION``, ``OBJECT_DEFINITION`` devuelve NULL y el
        ``default`` de la columna se pierde, aunque ``sys.columns`` siga indicando que
        lo tiene (N11).

        Returns:
            list[CatalogWarning]: Un aviso por cada tipo de información oculta.
        """
        return self._hidden_defaults_warnings()

    def get_security_warnings(self) -> list[str]:
        """
        SQL Server no tiene sesión de solo lectura: se avisa si el usuario puede
        escribir en la base (N15).

        Returns:
            List[str]: El aviso, si el usuario tiene algún permiso de escritura.
        """
        # Mismo orden que las filas de la consulta
        permissions = ["INSERT", "UPDATE", "DELETE", "ALTER", "CREATE TABLE"]
        query = """
        SELECT HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', p.name)
        FROM (VALUES (1, 'INSERT'), (2, 'UPDATE'), (3, 'DELETE'), (4, 'ALTER'),
                     (5, 'CREATE TABLE')) AS p(ord, name)
        ORDER BY p.ord
        """
        rows = self._execute_query(query)
        # El VALUES de la consulta da siempre una fila por permiso
        granted = [
            perm
            for perm, row in zip(permissions, rows, strict=False)
            if row and row[0] == 1
        ]
        if not granted:
            return []
        return [
            "El usuario de la conexión puede escribir en la base "
            f"({', '.join(granted)}). "
            "Scavengr solo ejecuta consultas de lectura sobre el catálogo y no "
            "modifica datos, pero SQL Server no permite abrir la "
            "sesión en modo de solo lectura. Usa un usuario de solo lectura "
            "(db_datareader)."
        ]

    def _hidden_defaults_warnings(self) -> list[CatalogWarning]:
        """Aviso de las columnas cuyo ``default`` no se ve sin ``VIEW DEFINITION``."""
        query = """
        SELECT s.name, t.name, c.name
        FROM sys.columns c WITH (NOLOCK)
        JOIN sys.tables t WITH (NOLOCK) ON c.object_id = t.object_id
        JOIN sys.schemas s WITH (NOLOCK) ON t.schema_id = s.schema_id
        WHERE c.default_object_id <> 0
          AND OBJECT_DEFINITION(c.default_object_id) IS NULL
          AND s.name NOT IN ('sys', 'INFORMATION_SCHEMA')
        ORDER BY s.name, t.name, c.column_id
        """
        hidden = [f"{row[0]}.{row[1]}.{row[2]}" for row in self._execute_query(query)]
        if not hidden:
            return []
        shown = ", ".join(hidden[:10]) + (
            f" y {len(hidden) - 10} más" if len(hidden) > 10 else ""
        )
        noun = "columna" if len(hidden) == 1 else "columnas"
        return [
            CatalogWarning(
                code="hidden_defaults",
                message=(
                    f"No se ven los valores por defecto de {len(hidden)} {noun} "
                    f"({shown}): falta el permiso VIEW DEFINITION. El DBML sale sin "
                    "esos default."
                ),
                objects=hidden,
            )
        ]

    def get_primary_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves primarias en SQL Server.

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada PK:
            (schema, table, column, position), con las columnas en el orden de la
            restricción.
        """
        query = """
        SELECT
            s.name AS schema_name,
            t.name AS table_name,
            c.name AS column_name,
            ic.key_ordinal AS position
        FROM
            sys.indexes i WITH (NOLOCK)
        JOIN
            sys.tables t WITH (NOLOCK) ON i.object_id = t.object_id
        JOIN
            sys.schemas s WITH (NOLOCK) ON t.schema_id = s.schema_id
        JOIN
            sys.index_columns ic WITH (NOLOCK) ON i.object_id = ic.object_id
                AND i.index_id = ic.index_id
        JOIN
            sys.columns c WITH (NOLOCK) ON ic.object_id = c.object_id
                AND ic.column_id = c.column_id
        WHERE
            i.is_primary_key = 1
            AND s.name NOT IN ('sys', 'INFORMATION_SCHEMA')
        ORDER BY
            s.name, t.name, ic.key_ordinal
        """
        return self._execute_query(query)

    def get_foreign_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves foráneas en SQL Server.

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada FK:
            (constraint, schema, table, column, ref_schema, ref_table, ref_column,
            position). Las FK compuestas tienen una fila por columna, en orden.
        """
        query = """
        SELECT
            fk.name AS constraint_name,
            s.name AS schema_name,
            tab.name AS table_name,
            col.name AS column_name,
            ref_s.name AS referenced_schema,
            ref_tab.name AS referenced_table,
            ref_col.name AS referenced_column,
            fkc.constraint_column_id AS position
        FROM
            sys.foreign_keys fk WITH (NOLOCK)
        JOIN
            sys.tables tab WITH (NOLOCK) ON fk.parent_object_id = tab.object_id
        JOIN
            sys.schemas s WITH (NOLOCK) ON tab.schema_id = s.schema_id
        JOIN
            sys.foreign_key_columns fkc WITH (NOLOCK)
                ON fk.object_id = fkc.constraint_object_id
        JOIN
            sys.columns col WITH (NOLOCK) ON fkc.parent_object_id = col.object_id
                AND fkc.parent_column_id = col.column_id
        JOIN
            sys.tables ref_tab WITH (NOLOCK)
                ON fk.referenced_object_id = ref_tab.object_id
        JOIN
            sys.schemas ref_s WITH (NOLOCK) ON ref_tab.schema_id = ref_s.schema_id
        JOIN
            sys.columns ref_col WITH (NOLOCK)
                ON fkc.referenced_object_id = ref_col.object_id
                AND fkc.referenced_column_id = ref_col.column_id
        WHERE
            s.name NOT IN ('sys', 'INFORMATION_SCHEMA')
        ORDER BY
            s.name, tab.name, fk.name, fkc.constraint_column_id
        """
        return self._execute_query(query)

    def get_indexes(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de índices en SQL Server.

        Solo las columnas clave, en su orden; las de ``INCLUDE`` no forman parte de
        la clave del índice y no se listan (A3).

        Returns:
            List[Tuple[Any, ...]]: (schema, table, index, type, is_unique, columns,
            is_expression), uno por índice.
        """
        query = """
        SELECT
            s.name AS schema_name,
            t.name AS table_name,
            i.name AS index_name,
            i.type_desc AS index_type,
            i.is_unique,
            ic.key_ordinal,
            c.name AS column_name
        FROM
            sys.indexes i WITH (NOLOCK)
        JOIN
            sys.tables t WITH (NOLOCK) ON i.object_id = t.object_id
        JOIN
            sys.schemas s WITH (NOLOCK) ON t.schema_id = s.schema_id
        JOIN
            sys.index_columns ic WITH (NOLOCK)
                ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN
            sys.columns c WITH (NOLOCK)
                ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        WHERE
            i.index_id > 0  -- Ignorar heaps
            -- La PK ya va en la columna ([pk]), como en PG y MySQL
            AND i.is_primary_key = 0
            AND ic.is_included_column = 0
            AND s.name NOT IN ('sys', 'INFORMATION_SCHEMA')
        ORDER BY
            s.name, t.name, i.name, ic.key_ordinal, ic.index_column_id
        """
        # SQL Server no tiene índices por expresión: cada elemento es una columna
        return group_index_rows([(*row, None) for row in self._execute_query(query)])

    def get_unextracted_objects(self) -> list[tuple[Any, ...]]:
        """
        Vistas, descripciones (``MS_Description``), procedimientos, funciones y
        triggers: SQL Server los tiene y esta versión no los extrae (N26).

        Returns:
            List[Tuple[Any, ...]]: (tipo, nombre), ordenados.
        """
        query = """
        SELECT N'vista' AS kind, s.name + N'.' + v.name AS name
        FROM sys.views v WITH (NOLOCK)
        JOIN sys.schemas s WITH (NOLOCK) ON s.schema_id = v.schema_id
        WHERE v.is_ms_shipped = 0
        UNION ALL
        SELECT N'comentario', s.name + N'.' + o.name
            + CASE WHEN ep.minor_id > 0 THEN N'.' + c.name ELSE N'' END
        FROM sys.extended_properties ep WITH (NOLOCK)
        JOIN sys.objects o WITH (NOLOCK) ON o.object_id = ep.major_id
        JOIN sys.schemas s WITH (NOLOCK) ON s.schema_id = o.schema_id
        LEFT JOIN sys.columns c WITH (NOLOCK)
            ON c.object_id = ep.major_id AND c.column_id = ep.minor_id
        WHERE ep.class = 1 AND ep.name = N'MS_Description' AND o.is_ms_shipped = 0
        UNION ALL
        SELECT CASE WHEN o.type = 'P' THEN N'procedimiento' ELSE N'función' END,
            s.name + N'.' + o.name
        FROM sys.objects o WITH (NOLOCK)
        JOIN sys.schemas s WITH (NOLOCK) ON s.schema_id = o.schema_id
        WHERE o.type IN ('P', 'FN', 'IF', 'TF') AND o.is_ms_shipped = 0
        UNION ALL
        SELECT N'trigger', s.name + N'.' + o.name + N'.' + t.name
        FROM sys.triggers t WITH (NOLOCK)
        JOIN sys.objects o WITH (NOLOCK) ON o.object_id = t.parent_id
        JOIN sys.schemas s WITH (NOLOCK) ON s.schema_id = o.schema_id
        WHERE t.parent_class = 1 AND t.is_ms_shipped = 0
        ORDER BY 1, 2
        """
        return [tuple(row) for row in self._execute_query(query)]

    def get_stored_procedures(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de procedimientos almacenados en SQL Server.

        Returns:
            List[Tuple[Any, ...]]: Lista de procedimientos almacenados con sus
            definiciones
        """
        query = """
        SELECT
            s.name AS schema_name,
            p.name AS procedure_name,
            m.definition AS definition
        FROM
            sys.procedures p
        JOIN
            sys.schemas s ON p.schema_id = s.schema_id
        JOIN
            sys.sql_modules m ON p.object_id = m.object_id
        ORDER BY
            s.name, p.name
        """
        return self._execute_query(query)

    def get_triggers(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de triggers en SQL Server.

        Returns:
            List[Tuple[Any, ...]]: Lista de triggers con sus definiciones
        """
        query = """
        SELECT
            s.name AS schema_name,
            t.name AS table_name,
            tr.name AS trigger_name,
            OBJECT_DEFINITION(tr.object_id) AS definition
        FROM
            sys.triggers tr
        JOIN
            sys.tables t ON tr.parent_id = t.object_id
        JOIN
            sys.schemas s ON t.schema_id = s.schema_id
        ORDER BY
            s.name, t.name, tr.name
        """
        return self._execute_query(query)

    def get_functions(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de funciones definidas por el usuario en SQL Server.

        Returns:
            List[Tuple[Any, ...]]: Lista de funciones con sus definiciones
        """
        query = """
        SELECT
            s.name AS schema_name,
            f.name AS function_name,
            t.name AS return_type,
            m.definition AS definition
        FROM
            sys.objects f
        JOIN
            sys.schemas s ON f.schema_id = s.schema_id
        JOIN
            sys.sql_modules m ON f.object_id = m.object_id
        JOIN
            sys.types t ON f.type = t.user_type_id
        WHERE
            f.type IN ('FN', 'IF', 'TF')
        ORDER BY
            s.name, f.name
        """
        return self._execute_query(query)

    def get_table_statistics(self) -> list[tuple[Any, ...]]:
        """
        Obtener estadísticas de tablas en SQL Server.

        Optimización: Usa índices agrupados y filtra particiones correctamente para
            evitar duplicados.

        Returns:
            List[Tuple[Any, ...]]: Lista de estadísticas de tablas
        """
        query = """
        SELECT
            s.name AS schema_name,
            t.name AS table_name,
            SUM(p.rows) AS row_count,
            CAST(SUM(a.total_pages) * 8 AS BIGINT) AS total_size_kb
        FROM
            sys.tables t WITH (NOLOCK)
        JOIN
            sys.schemas s WITH (NOLOCK) ON t.schema_id = s.schema_id
        JOIN
            sys.partitions p WITH (NOLOCK) ON t.object_id = p.object_id
        JOIN
            sys.allocation_units a WITH (NOLOCK) ON p.partition_id = a.container_id
        WHERE
            p.index_id IN (0, 1)  -- Heap o clustered index solamente
            AND s.name NOT IN ('sys', 'INFORMATION_SCHEMA')
        GROUP BY
            s.name, t.name
        ORDER BY
            s.name, t.name
        """
        return self._execute_query(query)


class MySQLScanner(MetadataScanner):
    """Escáner de metadatos específico para MySQL."""

    def get_columns(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de columnas en MySQL.

        El tipo es ``COLUMN_TYPE``, completo como en el DDL (``varchar(255)``,
        ``decimal(12,2)``, ``int(10) unsigned``), y no ``DATA_TYPE``, que lo deja
        sin longitud ni precisión (A3).

        Returns:
            List[Tuple[Any, ...]]: Lista de columnas con sus propiedades
        """
        query = """
        SELECT
            TABLE_SCHEMA AS schema_name,
            TABLE_NAME AS table_name,
            COLUMN_NAME AS column_name,
            COLUMN_TYPE AS data_type,
            IF(CHARACTER_MAXIMUM_LENGTH IS NULL, 0, CHARACTER_MAXIMUM_LENGTH)
                AS max_length,
            NUMERIC_PRECISION AS `precision`,
            IS_NULLABLE AS is_nullable,
            COLUMN_DEFAULT AS default_value
        FROM
            INFORMATION_SCHEMA.COLUMNS
        WHERE
            TABLE_SCHEMA = DATABASE()
        ORDER BY
            TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION
        """
        return self._execute_query(query)

    def get_primary_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves primarias en MySQL.

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada PK:
            (schema, table, column, position), con las columnas en el orden de la
            restricción.
        """
        query = """
        SELECT
            TABLE_SCHEMA AS schema_name,
            TABLE_NAME AS table_name,
            COLUMN_NAME AS column_name,
            ORDINAL_POSITION AS position
        FROM
            INFORMATION_SCHEMA.KEY_COLUMN_USAGE
        WHERE
            TABLE_SCHEMA = DATABASE()
            AND CONSTRAINT_NAME = 'PRIMARY'
        ORDER BY
            TABLE_NAME, ORDINAL_POSITION
        """
        return self._execute_query(query)

    def get_foreign_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves foráneas en MySQL.

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada FK:
            (constraint, schema, table, column, ref_schema, ref_table, ref_column,
            position). Las FK compuestas tienen una fila por columna, en orden.
        """
        query = """
        SELECT
            CONSTRAINT_NAME AS constraint_name,
            TABLE_SCHEMA AS schema_name,
            TABLE_NAME AS table_name,
            COLUMN_NAME AS column_name,
            REFERENCED_TABLE_SCHEMA AS referenced_schema,
            REFERENCED_TABLE_NAME AS referenced_table,
            REFERENCED_COLUMN_NAME AS referenced_column,
            ORDINAL_POSITION AS position
        FROM
            INFORMATION_SCHEMA.KEY_COLUMN_USAGE
        WHERE
            TABLE_SCHEMA = DATABASE()
            AND REFERENCED_TABLE_NAME IS NOT NULL
        ORDER BY
            TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION
        """
        return self._execute_query(query)

    def get_indexes(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de índices en MySQL y MariaDB.

        Una fila por columna, agrupada aquí: así el orden (``SEQ_IN_INDEX``) y la
        unicidad (``NON_UNIQUE``) salen tal cual del catálogo (A3). MySQL 8 tiene
        índices funcionales: su ``COLUMN_NAME`` es NULL y la expresión está en
        ``EXPRESSION``, una columna que MariaDB no tiene.

        Returns:
            List[Tuple[Any, ...]]: (schema, table, index, type, is_unique, columns,
            is_expression), uno por índice.
        """
        has_expression = self._execute_query(
            """
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = 'information_schema'
              AND TABLE_NAME = 'STATISTICS' AND COLUMN_NAME = 'EXPRESSION'
            """
        )
        expression = "EXPRESSION" if has_expression and has_expression[0][0] else "NULL"
        # El f-string solo elige entre dos literales fijos, nunca datos externos
        query = f"""
        SELECT
            TABLE_SCHEMA AS schema_name,
            TABLE_NAME AS table_name,
            INDEX_NAME AS index_name,
            INDEX_TYPE AS index_type,
            NON_UNIQUE AS non_unique,
            SEQ_IN_INDEX AS position,
            COLUMN_NAME AS column_name,
            {expression} AS expression
        FROM
            INFORMATION_SCHEMA.STATISTICS
        WHERE
            TABLE_SCHEMA = DATABASE()
            AND INDEX_NAME != 'PRIMARY'
        ORDER BY
            TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX
        """  # nosec B608
        rows = self._execute_query(query)
        return group_index_rows(
            [
                (
                    schema,
                    table,
                    name,
                    index_type,
                    not non_unique,
                    position,
                    column,
                    expr,
                )
                for (
                    schema,
                    table,
                    name,
                    index_type,
                    non_unique,
                    position,
                    column,
                    expr,
                ) in rows
            ]
        )

    def get_unextracted_objects(self) -> list[tuple[Any, ...]]:
        """
        Vistas, comentarios de tablas y columnas, rutinas y triggers: MySQL y MariaDB
        los tienen y esta versión no los extrae (N26).

        Returns:
            List[Tuple[Any, ...]]: (tipo, nombre), ordenados.
        """
        query = """
        SELECT 'vista' AS kind, CONCAT(TABLE_SCHEMA, '.', TABLE_NAME) AS name
        FROM INFORMATION_SCHEMA.VIEWS
        WHERE TABLE_SCHEMA = DATABASE()
        UNION ALL
        SELECT 'comentario', CONCAT(TABLE_SCHEMA, '.', TABLE_NAME)
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'
            AND TABLE_COMMENT <> ''
        UNION ALL
        SELECT 'comentario', CONCAT(TABLE_SCHEMA, '.', TABLE_NAME, '.', COLUMN_NAME)
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_COMMENT <> ''
        UNION ALL
        SELECT IF(ROUTINE_TYPE = 'PROCEDURE', 'procedimiento', 'función'),
            CONCAT(ROUTINE_SCHEMA, '.', ROUTINE_NAME)
        FROM INFORMATION_SCHEMA.ROUTINES
        WHERE ROUTINE_SCHEMA = DATABASE()
        UNION ALL
        SELECT 'trigger', CONCAT(TRIGGER_SCHEMA, '.', EVENT_OBJECT_TABLE, '.',
            TRIGGER_NAME)
        FROM INFORMATION_SCHEMA.TRIGGERS
        WHERE TRIGGER_SCHEMA = DATABASE()
        ORDER BY 1, 2
        """
        return [tuple(row) for row in self._execute_query(query)]


class PostgreSQLScanner(MetadataScanner):
    """Escáner de metadatos específico para PostgreSQL."""

    def get_columns(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de columnas en PostgreSQL.

        Optimización: Reduce cálculos de format_type y usa índices de catálogo
            optimizados.

        Returns:
            List[Tuple[Any, ...]]: Lista de columnas con sus propiedades
        """
        # El f-string solo interpola constantes de PostgreSQLOIDs, nunca datos externos
        query = f"""
        SELECT
            n.nspname AS schema_name,
            c.relname AS table_name,
            a.attname AS column_name,
            pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
            CASE
                WHEN a.atttypid IN ({PostgreSQLOIDs.CHAR}, {PostgreSQLOIDs.VARCHAR})
                THEN NULLIF(a.atttypmod - {PostgreSQLOIDs.TYPMOD_OFFSET}, -1)
                ELSE NULL
            END AS max_length,
            CASE
                WHEN a.atttypid = {PostgreSQLOIDs.NUMERIC}
                THEN pg_catalog.format_type(a.atttypid, a.atttypmod)
                ELSE NULL
            END AS precision,
            CASE WHEN a.attnotnull THEN 'NO' ELSE 'YES' END AS is_nullable,
            pg_catalog.pg_get_expr(d.adbin, d.adrelid) AS default_value
        FROM
            pg_catalog.pg_attribute a
        JOIN
            pg_catalog.pg_class c ON a.attrelid = c.oid
        JOIN
            pg_catalog.pg_namespace n ON c.relnamespace = n.oid
        LEFT JOIN
            pg_catalog.pg_attrdef d ON (a.attrelid, a.attnum) = (d.adrelid, d.adnum)
        WHERE
            a.attnum > 0
            AND NOT a.attisdropped
            AND c.relkind = 'r'
            AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
        ORDER BY
            n.nspname, c.relname, a.attnum
        """  # nosec B608
        return self._execute_query(query)

    def get_primary_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves primarias en PostgreSQL.

        Lee ``pg_constraint`` y no ``information_schema``: un usuario que no es dueño
        de las tablas (por ejemplo, uno de solo lectura) no ve sus restricciones en
        ``information_schema``, pero sí en el catálogo (C3).

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada PK:
            (schema, table, column, position), con las columnas en el orden de la
            restricción.
        """
        query = """
        SELECT
            ns.nspname AS schema_name,
            cl.relname AS table_name,
            a.attname AS column_name,
            k.ord AS position
        FROM pg_constraint c
        JOIN pg_class cl ON cl.oid = c.conrelid
        JOIN pg_namespace ns ON ns.oid = cl.relnamespace
        CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS k(att, ord)
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.att
        WHERE c.contype = 'p'
          AND ns.nspname NOT IN ('pg_catalog', 'information_schema')
        ORDER BY 1, 2, k.ord
        """
        return self._execute_query(query)

    def get_foreign_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves foráneas en PostgreSQL.

        Lee ``pg_constraint`` y no ``information_schema``: así salen las FK entre
        esquemas, cada columna emparejada con la suya en el orden de la restricción, y
        también las que ve un usuario que no es dueño de las tablas.

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada FK:
            (constraint, schema, table, column, ref_schema, ref_table, ref_column,
            position). Las FK compuestas tienen una fila por columna, en orden.
        """
        query = """
        SELECT
            c.conname AS constraint_name,
            ns.nspname AS schema_name,
            cl.relname AS table_name,
            a.attname AS column_name,
            rns.nspname AS referenced_schema,
            rcl.relname AS referenced_table,
            ra.attname AS referenced_column,
            k.ord AS position
        FROM pg_constraint c
        JOIN pg_class cl ON cl.oid = c.conrelid
        JOIN pg_namespace ns ON ns.oid = cl.relnamespace
        JOIN pg_class rcl ON rcl.oid = c.confrelid
        JOIN pg_namespace rns ON rns.oid = rcl.relnamespace
        CROSS JOIN LATERAL unnest(c.conkey, c.confkey) WITH ORDINALITY
            AS k(att, ref_att, ord)
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.att
        JOIN pg_attribute ra ON ra.attrelid = c.confrelid AND ra.attnum = k.ref_att
        WHERE c.contype = 'f'
          AND ns.nspname NOT IN ('pg_catalog', 'information_schema')
        ORDER BY 2, 3, 1, k.ord
        """
        return self._execute_query(query)

    def get_indexes(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de índices en PostgreSQL.

        Recorre las columnas clave del índice (``indnkeyatts``, sin las de
        ``INCLUDE``) en su orden. Un elemento con ``indkey`` 0 es una expresión y su
        texto sale de ``pg_get_indexdef`` (A3); los demás, del nombre de la columna.

        Returns:
            List[Tuple[Any, ...]]: (schema, table, index, type, is_unique, columns,
            is_expression), uno por índice.
        """
        query = """
        SELECT
            n.nspname AS schema_name,
            t.relname AS table_name,
            i.relname AS index_name,
            am.amname AS index_type,
            ix.indisunique AS is_unique,
            ARRAY(
                SELECT CASE WHEN ix.indkey[k - 1] = 0
                    THEN pg_catalog.pg_get_indexdef(ix.indexrelid, k, true)
                    ELSE (SELECT a.attname FROM pg_catalog.pg_attribute a
                          WHERE a.attrelid = ix.indrelid
                              AND a.attnum = ix.indkey[k - 1])
                END
                FROM generate_series(1, ix.indnkeyatts) AS k
                ORDER BY k
            ) AS columns,
            ARRAY(
                SELECT ix.indkey[k - 1] = 0
                FROM generate_series(1, ix.indnkeyatts) AS k
                ORDER BY k
            ) AS is_expression
        FROM
            pg_catalog.pg_index ix
        JOIN
            pg_catalog.pg_class i ON i.oid = ix.indexrelid
        JOIN
            pg_catalog.pg_class t ON t.oid = ix.indrelid
        JOIN
            pg_catalog.pg_namespace n ON n.oid = t.relnamespace
        JOIN
            pg_catalog.pg_am am ON i.relam = am.oid
        WHERE
            t.relkind = 'r'
            AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
            AND NOT ix.indisprimary
        ORDER BY
            n.nspname, t.relname, i.relname
        """
        return [
            (
                schema,
                table,
                name,
                index_type,
                bool(is_unique),
                list(columns),
                list(is_expression),
            )
            for schema, table, name, index_type, is_unique, columns, is_expression in (
                self._execute_query(query)
            )
        ]

    def get_unextracted_objects(self) -> list[tuple[Any, ...]]:
        """
        Vistas (también materializadas), tablas particionadas padre, tablas foráneas,
        tablas sin columnas, comentarios, funciones, procedimientos y triggers:
        PostgreSQL los tiene y esta versión no los extrae (N26). Las funciones que
        instala una extensión no cuentan.

        Returns:
            List[Tuple[Any, ...]]: (tipo, nombre), ordenados.
        """
        system = "('pg_catalog', 'information_schema', 'pg_toast')"
        # El f-string solo interpola la lista fija de esquemas del sistema
        query = f"""
        SELECT kind, name FROM (
            SELECT CASE c.relkind
                       WHEN 'v' THEN 'vista' WHEN 'm' THEN 'vista materializada'
                       WHEN 'p' THEN 'tabla particionada' WHEN 'f' THEN 'tabla foránea'
                   END AS kind,
                   n.nspname || '.' || c.relname AS name
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('v', 'm', 'p', 'f') AND n.nspname NOT IN {system}
            UNION ALL
            SELECT 'tabla sin columnas', n.nspname || '.' || c.relname
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind = 'r' AND n.nspname NOT IN {system}
              AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_attribute a
                              WHERE a.attrelid = c.oid AND a.attnum > 0
                                  AND NOT a.attisdropped)
            UNION ALL
            SELECT 'comentario', n.nspname || '.' || c.relname
                   || CASE WHEN d.objsubid > 0 THEN '.' || a.attname ELSE '' END
            FROM pg_catalog.pg_description d
            JOIN pg_catalog.pg_class c
              ON c.oid = d.objoid AND d.classoid = 'pg_catalog.pg_class'::regclass
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            LEFT JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
                AND a.attnum = d.objsubid
            WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname NOT IN {system}
            UNION ALL
            SELECT CASE p.prokind WHEN 'p' THEN 'procedimiento' ELSE 'función' END,
                   n.nspname || '.' || p.proname
            FROM pg_catalog.pg_proc p
            JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace
            WHERE p.prokind IN ('f', 'p') AND n.nspname NOT IN {system}
              AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_depend dep
                              WHERE dep.objid = p.oid AND dep.deptype = 'e')
            UNION ALL
            SELECT 'trigger', n.nspname || '.' || c.relname || '.' || t.tgname
            FROM pg_catalog.pg_trigger t
            JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE NOT t.tgisinternal AND n.nspname NOT IN {system}
        ) o
        ORDER BY 1, 2
        """  # nosec B608
        return [tuple(row) for row in self._execute_query(query)]


def create_scanner(connector: Any) -> MetadataScanner:
    """
    Crea el escáner apropiado según el tipo de conector.

    Obsoleta desde la 0.5; se quita en la 0.7. La extracción usa
    :func:`scavengr.infrastructure.source.scan`.

    Args:
        connector: Instancia de un conector de base de datos

    Returns:
        MetadataScanner: Escáner apropiado para el tipo de base de datos

    Raises:
        UnsupportedSource: Si el tipo de conector no es soportado
    """
    warnings.warn(
        "create_scanner está obsoleto y se quitará en la 0.7: usa scan de "
        "scavengr.infrastructure.source.",
        DeprecationWarning,
        stacklevel=2,
    )
    if isinstance(connector, MSSQLConnector):
        return MSSQLScanner(connector)
    elif isinstance(connector, MySQLConnector):
        return MySQLScanner(connector)
    elif isinstance(connector, PostgreSQLConnector):
        return PostgreSQLScanner(connector)
    else:
        raise UnsupportedSource(
            f"Tipo de conector no soportado: {type(connector).__name__}"
        )
