"""scavengr.infrastructure.database.base_scanner
=================================================

Base de los escáneres de metadatos: la clase abstracta ``MetadataScanner`` y
``group_index_rows``. Los escáneres de cada motor están en ``scanners``; los usa la
fuente de SQLAlchemy.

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
