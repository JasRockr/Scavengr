"""scavengr.core.interfaces
===========================

Interfaces (puertos) previstas para los adaptadores de infraestructura.

Hoy ningún adaptador las implementa y sus firmas no coinciden:
``DBMLFormatter.format()`` no recibe el esquema (escribe el catálogo que recibe al
crearse), ``DBMLParser.parse()`` devuelve un diccionario y ``OutputWriter`` escribe con
``write()``. Se exportan como contrato para el modelo canónico de la Fase 1.

Author: Json Rivera
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from scavengr.core.entities import DatabaseSchema


class IMetadataScanner(ABC):
    """Puerto para escanear metadata de bases de datos.

    Los adaptadores concretos implementan esta interfaz para
    diferentes motores de base de datos (PostgreSQL, MySQL, SQL Server, etc.).
    """

    @abstractmethod
    def scan_schema(self) -> DatabaseSchema:
        """Escanea el esquema de la base de datos y retorna estructura normalizada.

        Returns:
            DatabaseSchema: Esquema completo con tablas, relaciones e índices.

        Raises:
            ProcessingError: Si falla el escaneo de la base de datos.
        """
        pass

    @abstractmethod
    def get_columns(self) -> list[tuple[Any, ...]]:
        """Obtiene información de columnas de las tablas.

        Returns:
            List[Tuple]: Una fila por columna: (schema, table, column, data_type,
            max_length, precision, is_nullable, default), como los escáneres.
        """
        pass

    @abstractmethod
    def get_primary_keys(self) -> list[tuple[Any, ...]]:
        """Obtiene información de claves primarias.

        Returns:
            List[Tuple]: Una fila por columna de cada PK: (schema, table, column,
            position), con las columnas en el orden de la restricción.
        """
        pass

    @abstractmethod
    def get_foreign_keys(self) -> list[tuple[Any, ...]]:
        """Obtiene información de claves foráneas.

        Returns:
            List[Tuple]: Una fila por columna de cada FK: (constraint, schema, table,
            column, ref_schema, ref_table, ref_column, position). Las compuestas tienen
            una fila por columna, ordenadas por ``position``.
        """
        pass


class IParser(ABC):
    """Puerto para parsear archivos.

    Los adaptadores concretos implementan esta interfaz para
    diferentes formatos (DBML, SQL DDL, JSON, etc.).
    """

    @abstractmethod
    def parse(self, content: str) -> DatabaseSchema:
        """Parsea contenido y retorna esquema normalizado.

        Args:
            content (str): Contenido del archivo a parsear.

        Returns:
            DatabaseSchema: Esquema parseado y normalizado.

        Raises:
            InvalidFormatError: Si el formato no es válido.
            ProcessingError: Si falla el parsing.
        """
        pass

    @abstractmethod
    def parse_file(self, file_path: str | Path) -> DatabaseSchema:
        """Parsea un archivo y retorna esquema normalizado.

        Args:
            file_path (Union[str, Path]): Ruta al archivo a parsear.

        Returns:
            DatabaseSchema: Esquema parseado y normalizado.

        Raises:
            FileNotFoundError: Si el archivo no existe.
            InvalidFormatError: Si el formato no es válido.
        """
        pass


class IFormatter(ABC):
    """Puerto para formatear datos.

    Los adaptadores concretos implementan esta interfaz para
    diferentes formatos de salida (DBML, JSON, Markdown, etc.).
    """

    @abstractmethod
    def format(self, schema: DatabaseSchema) -> str:
        """Formatea un esquema a un formato específico.

        Args:
            schema (DatabaseSchema): Esquema a formatear.

        Returns:
            str: Contenido formateado como string.

        Raises:
            ProcessingError: Si falla el formateo.
        """
        pass


class IExporter(ABC):
    """Puerto para exportar datos.

    Los adaptadores concretos implementan esta interfaz para
    diferentes formatos de exportación (Excel, CSV, JSON, etc.).
    """

    @abstractmethod
    def export(self, data: Any, output_path: str | Path, format: str) -> None:
        """Exporta datos al formato y ubicación especificados.

        Args:
            data (Any): Datos a exportar.
            output_path (Union[str, Path]): Ruta del archivo de salida.
            format (str): Formato de exportación (csv, excel, json).

        Raises:
            InvalidFormatError: Si el formato no es soportado.
            ValidationError: Si no hay permisos de escritura.
            ProcessingError: Si falla la exportación.
        """
        pass

    @abstractmethod
    def supports_format(self, format: str) -> bool:
        """Verifica si el exportador soporta un formato.

        Args:
            format (str): Formato a verificar.

        Returns:
            bool: True si el formato es soportado.
        """
        pass
