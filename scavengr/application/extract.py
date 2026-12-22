"""Caso de uso para extracción de metadatos de base de datos.

Este módulo implementa la lógica de aplicación para extraer metadatos
de bases de datos y generar archivos DBML, orquestando los componentes
de infraestructura necesarios.

Examples:
    >>> from scavengr.application.extract import ExtractMetadata  # doctest: +SKIP
    >>> use_case = ExtractMetadata(db_config, generation_config)  # doctest: +SKIP
    >>> result = use_case.execute("output.dbml")  # doctest: +SKIP
    >>> print(result.success)  # doctest: +SKIP
    True

Author: Json Rivera
"""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import Engine

from scavengr.catalog import Catalog
from scavengr.core import catalog_warnings
from scavengr.core.catalog_projection import dbml_warnings, to_database_schema
from scavengr.core.entities import DatabaseSchema
from scavengr.infrastructure.cache import MetadataCache
from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.infrastructure.source import (
    ScanResult,
    create_engine_from_config,
    scan,
)

logger = logging.getLogger(__name__)


@dataclass
class ExtractionResult:
    """Resultado de la extracción de metadatos.

    Attributes:
        success (bool): Indica si la extracción fue exitosa.
        output_path (str): Ruta del archivo generado.
        tables_count (int): Número de tablas extraídas.
        columns_count (int): Número de columnas extraídas.
        relationships_count (int): Número de relaciones extraídas.
        indexes_count (int): Número de índices extraídos.
        file_size (int): Tamaño del archivo generado en bytes.
        error_message (Optional[str]): Mensaje de error si la extracción falló.
        from_cache (bool): Si los metadatos salieron de la caché y no de la base.
        warnings (List[str]): Información que no se pudo ver (permisos, tablas sin
            PK visible…). Vacía si la extracción vio todo lo esperado.
        security_warnings (List[str]): Riesgos de seguridad de la conexión, como un
            usuario que puede escribir donde la sesión no se puede abrir en solo
            lectura. Vacía si no hay nada que advertir.
        read_only_session (Optional[bool]): True si la sesión se abrió en modo de
            solo lectura; False si el motor no lo permite o falló; None si no hubo
            conexión (metadatos de la caché).
        catalog (Optional[Catalog]): Los metadatos en el contrato
            ``scavengr.catalog/v1``, con los mismos avisos (con código y objetos).
            None si la extracción falló.
    """

    success: bool
    output_path: str = ""
    tables_count: int = 0
    columns_count: int = 0
    relationships_count: int = 0
    indexes_count: int = 0
    file_size: int = 0
    error_message: str | None = None
    from_cache: bool = False
    warnings: list[str] = field(default_factory=list)
    security_warnings: list[str] = field(default_factory=list)
    read_only_session: bool | None = None
    catalog: Catalog | None = None


class ExtractMetadata:
    """Caso de uso para extraer metadatos de una base de datos.

    Orquesta el proceso completo de:
    1. Conexión a la base de datos, en solo lectura si el motor lo permite
    2. Lectura del catálogo ``scavengr.catalog/v1`` con SQLAlchemy Inspector (o de
       la caché, si se pidió)
    3. Generación del archivo DBML a partir del catálogo

    Args:
        db_config (Dict[str, Any]): Configuración de base de datos.
        generation_config (Dict[str, Any]): Configuración de generación.

    Examples:
        >>> db_config = {  # doctest: +SKIP
        ...     'type': 'postgresql',
        ...     'host': 'localhost',
        ...     'port': 5432,
        ...     'name': 'mydb',
        ...     'user': 'user',
        ...     'password': 'pass'
        ... }
        >>> gen_config = {'source_system': {'name': 'MySystem'}}  # doctest: +SKIP
        >>> use_case = ExtractMetadata(db_config, gen_config)  # doctest: +SKIP
        >>> result = use_case.execute("output.dbml")  # doctest: +SKIP
    """

    def __init__(
        self,
        db_config: dict[str, Any],
        generation_config: dict[str, Any] | None = None,
        use_cache: bool = False,
        force_refresh: bool = False,
        progress: Callable[[str], None] | None = None,
    ) -> None:
        """Inicializa el caso de uso de extracción.

        Args:
            db_config (Dict[str, Any]): Configuración de conexión a BD.
            generation_config (Optional[Dict[str, Any]]): Configuración de generación.
            use_cache (bool): Si True, usa caching de metadatos. Default: False.
            force_refresh (bool): Si True, invalida cache existente. Default: False.
            progress: Opcional. Se llama con el paso en curso ("Leyendo columnas…")
                para que quien llama lo muestre; la librería no escribe en la consola.
        """
        self.db_config = db_config
        self.generation_config = generation_config or {}
        # El de la extracción en curso; se libera al terminar
        self.engine: Engine | None = None
        self.use_cache = use_cache
        self.force_refresh = force_refresh
        self._progress = progress
        self.cache: MetadataCache | None = None
        # Lo que el DBML no pudo representar tal cual (lo informa el formatter, N19–N25)
        self._dbml_gaps: list[str] = []

        # Inicializar cache si está habilitado
        if self.use_cache:
            # Carpeta de caché del usuario (o SCAVENGR_CACHE_DIR), en JSON, 24 horas
            self.cache = MetadataCache()

    def execute(self, output_path: str) -> ExtractionResult:
        """Ejecuta la extracción de metadatos.

        Args:
            output_path (str): Ruta donde guardar el archivo DBML.

        Returns:
            ExtractionResult: Resultado de la operación con estadísticas. Los errores
            (conexión, consultas, escritura) no se lanzan: llegan con ``success=False``
            y el mensaje en ``error_message``.
        """
        try:
            logger.info("Iniciando extracción de metadatos...")
            logger.debug(
                f"Configuración BD: {self.db_config['type']} en "
                f"{self.db_config['host']}"
            )
            logger.debug(f"Archivo destino: {output_path}")
            logger.debug(
                f"Cache: {'habilitado' if self.use_cache else 'deshabilitado'}, "
                f"Force refresh: {self.force_refresh}"
            )

            catalog = self._cached_catalog()
            from_cache = catalog is not None
            scan_result: ScanResult | None = None
            if catalog is None:
                scan_result = self._scan()
                catalog = scan_result.catalog
                if self.use_cache and self.cache:
                    logger.debug("Guardando el catálogo en la caché...")
                    self.cache.save(
                        self.db_config,
                        {"catalog": catalog.model_dump(mode="json", by_alias=True)},
                    )

            # El DBML de la 0.0.5, sacado del catálogo, con lo que no se pudo ver
            # comentado (N30)
            self._step("Armando el esquema…")
            schema = self._dbml_schema(catalog)
            self._generate_dbml(schema, output_path)
            file_size = os.path.getsize(output_path)

            result = ExtractionResult(
                success=True,
                output_path=output_path,
                tables_count=len(schema.tables),
                columns_count=sum(len(table.columns) for table in schema.tables),
                relationships_count=len(schema.relationships),
                indexes_count=len(schema.indexes),
                file_size=file_size,
                from_cache=from_cache,
                warnings=self._visibility_warnings(schema),
                security_warnings=(
                    list(scan_result.security_warnings) if scan_result else []
                ),
                read_only_session=scan_result.read_only if scan_result else None,
                catalog=catalog,
            )
            for warning in result.warnings:
                logger.debug(f"Aviso de visibilidad: {warning}")

            logger.info(
                f"Extracción completada: "
                f"{result.tables_count} tablas, "
                f"{result.columns_count} columnas, "
                f"{result.relationships_count} relaciones"
            )

            return result

        except Exception as e:
            logger.debug("Error en extracción", exc_info=True)
            return ExtractionResult(success=False, error_message=str(e))
        finally:
            self._disconnect()

    def _cached_catalog(self) -> Catalog | None:
        """El catálogo de la caché, si hay uno vigente y válido."""
        if not (self.use_cache and self.cache):
            return None
        self._step("Buscando en la caché…")
        cached = self.cache.load(self.db_config, self.force_refresh)
        if not cached:
            return None
        try:
            catalog = Catalog.model_validate(cached["catalog"])
        except (KeyError, TypeError, PydanticValidationError) as e:
            # Una entrada dañada no corta la extracción: se lee de la base
            logger.warning(f"La caché no trae un catálogo válido; se ignora: {e}")
            return None
        logger.info("Catálogo cargado de la caché (sin conexión a la base)")
        return catalog

    def _scan(self) -> ScanResult:
        """Lee la base con la fuente de SQLAlchemy (solo lectura si el motor deja).

        Raises:
            ConnectionFailed: Si no se puede conectar.
            ProcessingError: Si el motor rechaza una consulta de metadatos.
        """
        self._step(
            f"Conectando a {self.db_config.get('type')} en "
            f"{self.db_config.get('host')}…"
        )
        self.engine = create_engine_from_config(self.db_config)
        return scan(self.engine, progress=self._progress)

    def _dbml_schema(self, catalog: Catalog) -> DatabaseSchema:
        """El esquema del que se escribe el DBML, con su encabezado."""
        schema = to_database_schema(catalog, name=str(self.db_config.get("name", "")))
        schema.metadata.update(
            {
                "source_system": self.generation_config.get("source_system", {}),
                "database_info": {
                    "type": self.db_config["type"],
                    "host": self.db_config["host"],
                    "database": self.db_config["name"],
                },
                "extraction_date": datetime.now().isoformat(),
                "visibility_warnings": [
                    warning.message for warning in dbml_warnings(catalog)
                ],
            }
        )
        return schema

    def _visibility_warnings(self, schema: DatabaseSchema) -> list[str]:
        """Avisos de visibilidad incompleta: nunca un éxito silencioso con datos a
        medias.

        Args:
            schema: El esquema del DBML, con sus avisos y sus objetos no extraídos.

        Returns:
            List[str]: Avisos para ``ExtractionResult.warnings``.
        """
        warnings = list(schema.metadata["visibility_warnings"])
        unextracted = catalog_warnings.summarize_unextracted(
            schema.metadata["unextracted"]
        )
        if unextracted:
            warnings.append(
                f"La base tiene objetos que esta versión no extrae: {unextracted}. "
                "Van listados al inicio del DBML."
            )
        warnings.extend(self._dbml_gaps)
        return warnings

    def _step(self, message: str) -> None:
        """Avisa el paso en curso a quien llama, si pidió saberlo."""
        if self._progress:
            self._progress(message)

    def _generate_dbml(self, schema: DatabaseSchema, output_path: str) -> None:
        """Genera archivo DBML desde el esquema de dominio.

        Args:
            schema (DatabaseSchema): Esquema normalizado.
            output_path (str): Ruta del archivo de salida.
        """
        logger.info("Generando archivo DBML...")
        self._step("Escribiendo el DBML…")

        # Crear directorio si no existe
        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)

        # Generar DBML usando formatter con entidad de dominio
        formatter = DBMLFormatter(schema=schema, metadata=schema.metadata)
        dbml_content = formatter.format()
        self._dbml_gaps = list(formatter.gaps)

        # Guardar archivo
        with open(output_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(dbml_content)

        logger.info(f"Archivo DBML guardado: {output_path}")

    def _disconnect(self) -> None:
        """Libera el ``Engine`` (y su conexión, si quedó alguna)."""
        if self.engine is not None:
            self.engine.dispose()
            self.engine = None
