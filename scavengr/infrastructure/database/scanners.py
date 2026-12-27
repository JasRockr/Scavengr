"""scavengr.infrastructure.database.scanners
=============================================

Las consultas al catálogo del sistema de cada motor (SQL Server, MySQL/MariaDB y
PostgreSQL) que la fuente de SQLAlchemy usa para lo que Inspector no da: el método y
los elementos de cada índice, los avisos de visibilidad y de seguridad y los objetos que
esta versión no extrae. Son internos de la fuente; la estructura (tablas, columnas, PK y
FK) sale de Inspector.

Los tres devuelven los índices con la misma forma:
(schema, table, index, type, is_unique, columns, is_expression).

- SQL Server: hints NOLOCK en todas las consultas y sin los esquemas del sistema
  ('sys', 'INFORMATION_SCHEMA').
- MySQL: índices leídos por columna desde STATISTICS y agrupados en Python; índices
  funcionales de MySQL 8 desde la columna EXPRESSION, si existe.
- PostgreSQL: índices por expresión con pg_get_indexdef(índice, columna, true); sin
  pg_toast, pg_catalog ni information_schema.

Author: Json Rivera
"""

from typing import Any

from scavengr.catalog import CatalogWarning
from scavengr.infrastructure.database.base_scanner import (
    MetadataScanner,
    group_index_rows,
)

# El tipo de una columna de SQL Server, completo como en el DDL (N18): lo usa la fuente
# con SQLAlchemy (F9). Alias: c = sys.columns, ty = sys.types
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
                    f"({shown}): falta el permiso VIEW DEFINITION. Esos default no "
                    "se extraen."
                ),
                objects=hidden,
            )
        ]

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


class MySQLScanner(MetadataScanner):
    """Escáner de metadatos específico para MySQL."""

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
