"""scavengr.infrastructure.database.base_scanner
=================================================

Base de los escáneres de metadatos: la clase abstracta ``MetadataScanner``, que arma
``get_schema_info()`` con lo que devuelve cada motor, y ``group_index_rows``. Los
escáneres de cada motor están en ``scanners``.

Author: Json Rivera
"""

from abc import ABC, abstractmethod
from typing import Any

from scavengr.catalog import CatalogWarning
from scavengr.infrastructure.database.connector import DatabaseConnector


def group_index_rows(rows: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
    """
    Agrupa en un índice por tupla las filas que el motor devuelve por columna.

    Args:
        rows: Una fila por elemento del índice:
            (schema, table, index, type, is_unique, position, column, expression).
            ``column`` es None cuando el elemento es una expresión.

    Returns:
        List[Tuple[Any, ...]]: (schema, table, index, type, is_unique, columns,
        is_expression), con ``columns`` en el orden del índice y el tipo en minúsculas.
        Los índices salen en el orden en que aparecen por primera vez.
    """
    grouped: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    for (
        schema,
        table,
        name,
        index_type,
        is_unique,
        position,
        column,
        expression,
    ) in rows:
        entry = grouped.setdefault(
            (schema, table, name),
            {
                "type": index_type.lower() if index_type else None,
                "unique": bool(is_unique),
                "items": [],
            },
        )
        is_expression = column is None
        entry["items"].append(
            (position, expression if is_expression else column, is_expression)
        )

    result: list[tuple[Any, ...]] = []
    for (schema, table, name), entry in grouped.items():
        items = sorted(entry["items"], key=lambda item: item[0])
        result.append(
            (
                schema,
                table,
                name,
                entry["type"],
                entry["unique"],
                [item[1] for item in items],
                [item[2] for item in items],
            )
        )
    return result


class MetadataScanner(ABC):
    """Clase abstracta base para escaneo de metadata en bases de datos."""

    def __init__(self, connector: DatabaseConnector) -> None:
        """
        Inicializar el escáner con un conector de base de datos.

        Args:
            connector: Conector de base de datos inicializado
        """
        self.connector = connector
        self.connection = connector.connection
        self.cursor = None

    def _execute_query(
        self, query: str, params: list[Any] | None = None
    ) -> list[tuple[Any, ...]]:
        """
        Ejecuta una consulta en la base de datos y devuelve los resultados.

        Args:
            query: Consulta SQL a ejecutar
            params: Parámetros para la consulta (opcional)

        Returns:
            List[Tuple[Any, ...]]: Resultados de la consulta
        """
        result = self.connector.execute_query(query, params)
        if isinstance(result, list):
            return result
        return []

    @abstractmethod
    def get_columns(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de columnas de las tablas.

        Returns:
            List[Tuple[Any, ...]]: Lista de tuplas con información de columnas
                        (schema, table, column_name, data_type, max_length, precision,
                        is_nullable, default_value)
        """
        pass

    @abstractmethod
    def get_primary_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves primarias.

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada PK:
            (schema, table, column, position), en el orden de la restricción.
        """
        pass

    @abstractmethod
    def get_foreign_keys(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de claves foráneas.

        Returns:
            List[Tuple[Any, ...]]: Una fila por columna de cada FK: (constraint, schema,
            table, column, ref_schema, ref_table, ref_column, position).
        """
        pass

    @abstractmethod
    def get_indexes(self) -> list[tuple[Any, ...]]:
        """
        Obtener información de índices.

        Las PK no se incluyen: el DBML ya las marca en la columna.

        Returns:
            List[Tuple[Any, ...]]: Un índice por tupla:
                (schema, table, index, type, is_unique, columns, is_expression).
                ``columns`` va en el orden del índice; cada elemento es un nombre de
                columna o, si su ``is_expression`` es True, una expresión.
        """
        pass

    def close_cursor(self) -> None:
        """Cerrar el cursor si está abierto."""
        if self.cursor:
            self.cursor.close()
            self.cursor = None

    def get_visibility_issues(self) -> list[CatalogWarning]:
        """
        Lo que el usuario no puede ver en la base, con código y objetos afectados.

        Cada motor puede detectar sus propios casos (por ejemplo, permisos que ocultan
        definiciones). La extracción los incluye en ``ExtractionResult.warnings`` (el
        mensaje) y en ``catalog.warnings`` (completos).

        Returns:
            list[CatalogWarning]: Avisos; vacía si no se detecta nada oculto.
        """
        return []

    def get_visibility_warnings(self) -> list[str]:
        """
        Los mensajes de :meth:`get_visibility_issues`.

        Returns:
            List[str]: Avisos; vacía si no se detecta nada oculto.
        """
        return [issue.message for issue in self.get_visibility_issues()]

    def get_unextracted_objects(self) -> list[tuple[str, str]]:
        """
        Objetos que la base tiene y esta versión no extrae (vistas, comentarios,
        procedimientos, triggers…), para avisarlos en vez de callarlos (N26).

        Returns:
            List[Tuple[str, str]]: (tipo, nombre), con tipos en español y en singular
            (``vista``, ``comentario``, ``tabla sin columnas``…). Vacía por defecto.
        """
        return []

    def get_security_warnings(self) -> list[str]:
        """
        Avisos de seguridad sobre la conexión, como un usuario con permisos de escritura
        en un motor que no permite abrir la sesión en solo lectura.

        Returns:
            List[str]: Avisos; vacía si no hay nada que advertir.
        """
        return []

    def get_schema_info(self) -> dict[str, Any]:
        """
        Obtener información completa del esquema de la base de datos.

        Las tablas se identifican por ``(schema, table)``: dos tablas con el mismo
        nombre en esquemas distintos son entradas distintas.

        Returns:
            Dict[str, Any]: ``{"tables": [...]}``, una entrada por tabla con su
            esquema, columnas, PK (en orden), FK (una por restricción) e índices.
        """
        columns = self.get_columns()
        primary_keys = self.get_primary_keys()
        foreign_keys = self.get_foreign_keys()
        indexes = self.get_indexes()

        tables: dict[tuple[str, str], dict[str, Any]] = {}

        # Columnas: (schema, table, column, data_type, max_length, precision,
        # is_nullable, default)
        for column in columns:
            (
                schema,
                table,
                column_name,
                dtype,
                max_length,
                precision,
                is_nullable,
                default,
            ) = column[:8]
            entry = tables.setdefault(
                (schema, table),
                {
                    "schema": schema,
                    "table": table,
                    "columns": [],
                    "primary_key": [],
                    "foreign_keys": [],
                    "indexes": [],
                },
            )
            entry["columns"].append(
                {
                    "name": column_name,
                    "data_type": dtype,
                    "max_length": max_length,
                    "precision": precision,
                    "is_nullable": is_nullable,
                    "default_value": default,
                }
            )

        # PK: (schema, table, column, position)
        for schema, table, column_name, _position in sorted(
            (tuple(pk[:4]) for pk in primary_keys), key=lambda pk: (pk[0], pk[1], pk[3])
        ):
            if (schema, table) in tables:
                tables[(schema, table)]["primary_key"].append(column_name)

        # FK, una por restricción: (constraint, schema, table, column, ref_schema,
        # ref_table, ref_column, position)
        grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for fk in sorted(foreign_keys, key=lambda fk: (fk[1], fk[2], fk[0], fk[7])):
            name, schema, table, column_name, ref_schema, ref_table, ref_column = fk[:7]
            if (schema, table) not in tables:
                continue
            constraint = grouped.get((schema, table, name))
            if constraint is None:
                constraint = {
                    "name": name,
                    "columns": [],
                    "references_table": f"{ref_schema}.{ref_table}",
                    "references_columns": [],
                }
                grouped[(schema, table, name)] = constraint
                tables[(schema, table)]["foreign_keys"].append(constraint)
            constraint["columns"].append(column_name)
            constraint["references_columns"].append(ref_column)

        # Índices: (schema, table, index, type, is_unique, columns, is_expression)
        for (
            schema,
            table,
            name,
            index_type,
            is_unique,
            idx_columns,
            is_expression,
        ) in indexes:
            if (schema, table) in tables:
                tables[(schema, table)]["indexes"].append(
                    {
                        "name": name,
                        "type": index_type,
                        "unique": is_unique,
                        "columns": list(idx_columns),
                        "is_expression": list(is_expression),
                    }
                )

        # Construir resultado final
        schema_info = {"tables": [info for info in tables.values()]}

        return schema_info
