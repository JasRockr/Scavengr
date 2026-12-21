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
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import scavengr
from scavengr.catalog import (
    UNEXTRACTED_KINDS,
    Catalog,
    CatalogWarning,
    ForeignKey,
    Generator,
    IndexElement,
    PrimaryKey,
    Source,
    Unextracted,
)
from scavengr.catalog import Column as CatalogColumn
from scavengr.catalog import Index as CatalogIndex
from scavengr.catalog import Table as CatalogTable
from scavengr.core.entities import Column, DatabaseSchema, Index, Relationship, Table
from scavengr.infrastructure.cache import MetadataCache
from scavengr.infrastructure.database import create_connector, create_scanner
from scavengr.infrastructure.database.base_scanner import MetadataScanner
from scavengr.infrastructure.database.connector import DatabaseConnector
from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.utils.exceptions import ProcessingError

logger = logging.getLogger(__name__)


# Plural de cada tipo de objeto no extraído, en el orden en que se resumen
_UNEXTRACTED_PLURALS = {
    "tabla particionada": "tablas particionadas",
    "tabla foránea": "tablas foráneas",
    "tabla sin columnas": "tablas sin columnas",
    "vista": "vistas",
    "vista materializada": "vistas materializadas",
    "comentario": "comentarios",
    "función": "funciones",
    "procedimiento": "procedimientos",
    "trigger": "triggers",
}


def _summarize_unextracted(objects: list[Any]) -> str:
    """``1 vista, 2 comentarios``: cuántos objetos hay de cada tipo."""
    counts: dict[str, int] = {}
    for kind, _name in objects:
        counts[kind] = counts.get(kind, 0) + 1
    order = list(_UNEXTRACTED_PLURALS) + sorted(set(counts) - set(_UNEXTRACTED_PLURALS))
    return ", ".join(
        f"{counts[kind]} "
        f"{kind if counts[kind] == 1 else _UNEXTRACTED_PLURALS.get(kind, kind)}"
        for kind in order
        if kind in counts
    )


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
    1. Conexión a la base de datos
    2. Extracción de metadatos (tablas, columnas, relaciones, índices)
    3. Normalización a entidades de dominio
    4. Generación de archivo DBML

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
        self.connector: DatabaseConnector | None = None
        self.scanner: MetadataScanner | None = None
        self.use_cache = use_cache
        self.force_refresh = force_refresh
        self._progress = progress
        self.cache: MetadataCache | None = None
        # Avisos de seguridad de la última conexión (ver _extract_raw_metadata)
        self._security_warnings: list[str] = []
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

            # Paso 0: Intentar cargar desde cache
            raw_metadata: dict[str, Any] | None = None
            if self.use_cache and self.cache:
                self._step("Buscando en la caché…")
                logger.debug("Paso 0: Verificando cache...")
                raw_metadata = self.cache.load(self.db_config, self.force_refresh)
                if raw_metadata:
                    logger.info("Metadatos cargados desde cache (sin conexión a BD)")

            from_cache = raw_metadata is not None

            # Si no hay cache válido, extraer de BD
            if raw_metadata is None:
                # Paso 1: Conectar a la base de datos
                logger.debug("Paso 1: Conectando a base de datos...")
                self._step(
                    f"Conectando a {self.db_config.get('type')} en "
                    f"{self.db_config.get('host')}…"
                )
                self._connect()
                logger.debug("Conexión establecida exitosamente")

                # Paso 2: Extraer metadatos raw
                logger.debug("Paso 2: Extrayendo metadatos raw...")
                raw_metadata = self._extract_raw_metadata()

                # Guardar en cache si está habilitado
                if self.use_cache and self.cache:
                    logger.debug("Guardando metadatos en cache...")
                    self.cache.save(self.db_config, raw_metadata)

            # Contar tablas únicas desde las columnas si no hay tables explícitas
            tables_count = len(raw_metadata.get("tables", [])) or len(
                set(col[1] for col in raw_metadata.get("columns", []))
            )
            logger.debug(
                f"Metadatos procesados: {tables_count} tablas, "
                f"{len(raw_metadata.get('columns', []))} columnas"
            )

            # Paso 3: Normalizar a entidades de dominio
            logger.debug("Paso 3: Normalizando a entidades de dominio...")
            self._step("Armando el esquema…")
            schema = self._normalize_to_domain_entities(raw_metadata)
            logger.debug(
                f"Esquema normalizado: {len(schema.tables)} tablas, "
                f"{sum(len(t.columns) for t in schema.tables)} columnas"
            )

            # Paso 4: Generar archivo DBML, con lo que no se pudo ver comentado (N30)
            schema.metadata["visibility_warnings"] = self._scan_warnings(
                raw_metadata, schema
            )
            self._generate_dbml(schema, output_path)

            # Paso 5: Cerrar conexión
            self._disconnect()

            # Paso 6: Construir resultado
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
                warnings=self._visibility_warnings(raw_metadata, schema),
                security_warnings=[] if from_cache else list(self._security_warnings),
                read_only_session=(
                    None
                    if from_cache
                    else bool(getattr(self.connector, "read_only", False) is True)
                ),
                catalog=self._build_catalog(raw_metadata, schema),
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
            self._disconnect()  # Asegurar desconexión incluso en error

            return ExtractionResult(success=False, error_message=str(e))

    def _connect(self) -> None:
        """Establece conexión a la base de datos.

        Raises:
            ConnectionFailed: Si no se puede establecer la conexión.
        """
        logger.info(f"Conectando a {self.db_config['type']}...")

        # Crear conector
        self.connector = create_connector(self.db_config)

        # Establecer conexión
        self.connector.connect()

        # Crear scanner
        self.scanner = create_scanner(self.connector)

        logger.info("Conexión establecida exitosamente")

    def _extract_raw_metadata(self) -> dict[str, Any]:
        """Extrae metadatos raw de la base de datos.

        Returns:
            Dict[str, Any]: Metadatos en formato raw (tuplas).
        """
        logger.info("Extrayendo metadatos...")

        if not self.scanner:
            raise ProcessingError("la extracción", "el escáner no se inicializó")

        # Extraer cada tipo de metadata
        tables_data: list[Any] = (
            self.scanner.get_tables() if hasattr(self.scanner, "get_tables") else []
        )
        self._step("Leyendo columnas…")
        columns_data = self.scanner.get_columns()
        self._step("Leyendo llaves foráneas…")
        foreign_keys_data = self.scanner.get_foreign_keys()
        self._step("Leyendo llaves primarias…")
        primary_keys_data: list[Any] = (
            self.scanner.get_primary_keys()
            if hasattr(self.scanner, "get_primary_keys")
            else []
        )
        self._step("Leyendo índices…")
        indexes_data: list[Any] = (
            self.scanner.get_indexes() if hasattr(self.scanner, "get_indexes") else []
        )
        # Lo que la base tiene y esta versión no extrae: se avisa, nunca se calla (N26)
        self._step("Buscando lo que esta versión no extrae…")
        unextracted_data: list[Any] = [
            tuple(row) for row in self.scanner.get_unextracted_objects()
        ]

        logger.info(
            f"Encontradas: "
            f"{len(set(col[1] for col in columns_data))} tablas, "
            f"{len(columns_data)} columnas, "
            f"{len(foreign_keys_data)} relaciones, "
            f"{len(indexes_data)} índices"
        )

        # Lo que el usuario no puede ver; se guarda con los metadatos para que también
        # se avise cuando salen de la caché
        visibility_warnings: list[str] = list(self.scanner.get_visibility_warnings())
        visibility_issues = [
            issue.model_dump() for issue in self.scanner.get_visibility_issues()
        ]

        # Avisos de seguridad de esta conexión: no se guardan en la caché, porque al
        # leer de la caché no hay conexión
        self._security_warnings = []
        if self.connector:
            self._security_warnings.extend(
                getattr(self.connector, "session_warnings", []) or []
            )
        self._security_warnings.extend(self.scanner.get_security_warnings())

        return {
            "tables": tables_data,
            "columns": columns_data,
            "foreign_keys": foreign_keys_data,
            "primary_keys": primary_keys_data,
            "indexes": indexes_data,
            "visibility_warnings": visibility_warnings,
            "visibility_issues": visibility_issues,
            "unextracted": unextracted_data,
            # Viaja con los metadatos a la caché: el catálogo dice cuándo se leyó la
            # base, también si sale de la caché
            "extracted_at": datetime.now(UTC).isoformat(),
        }

    def _visibility_warnings(
        self, raw_metadata: dict[str, Any], schema: DatabaseSchema
    ) -> list[str]:
        """Avisos de visibilidad incompleta: nunca un éxito silencioso con datos a
        medias.

        Args:
            raw_metadata: Metadatos crudos (con los avisos del escáner).
            schema: Esquema ya normalizado.

        Returns:
            List[str]: Avisos para ``ExtractionResult.warnings``.
        """
        warnings = self._scan_warnings(raw_metadata, schema)
        unextracted = _summarize_unextracted(raw_metadata.get("unextracted", []))
        if unextracted:
            warnings.append(
                f"La base tiene objetos que esta versión no extrae: {unextracted}. "
                "Van listados al inicio del DBML."
            )
        warnings.extend(self._dbml_gaps)
        return warnings

    def _scan_warnings(
        self, raw_metadata: dict[str, Any], schema: DatabaseSchema
    ) -> list[str]:
        """Los mensajes de :meth:`_scan_issues`.

        Args:
            raw_metadata: Metadatos crudos (con los avisos del escáner).
            schema: Esquema ya normalizado.

        Returns:
            List[str]: Avisos de visibilidad.
        """
        return [issue.message for issue in self._scan_issues(raw_metadata, schema)]

    def _scan_issues(
        self, raw_metadata: dict[str, Any], schema: DatabaseSchema
    ) -> list[CatalogWarning]:
        """Lo que el usuario no pudo ver: sin tablas, sin PK o lo que avisa el escáner.

        Va en el resultado y, comentado, al inicio del DBML (N30).

        Args:
            raw_metadata: Metadatos crudos (con los avisos del escáner).
            schema: Esquema ya normalizado.

        Returns:
            list[CatalogWarning]: Avisos de visibilidad, con código y objetos. Un
            aviso del escáner que solo llega como texto (un escáner propio, por
            ejemplo) va con el código ``limited_visibility``.
        """
        issues: list[CatalogWarning] = []
        if not schema.tables:
            issues.append(
                CatalogWarning(
                    code="no_tables",
                    message=(
                        "No se encontró ninguna tabla: la base está vacía o el usuario "
                        "no tiene permiso para ver sus tablas."
                    ),
                )
            )
        elif not raw_metadata.get("primary_keys"):
            n = len(schema.tables)
            sujeto = (
                "La tabla no tiene" if n == 1 else f"Ninguna de las {n} tablas tiene"
            )
            issues.append(
                CatalogWarning(
                    code="no_primary_keys",
                    message=(
                        f"{sujeto} llave primaria visible: puede que el usuario no "
                        "tenga permiso para ver las restricciones o que la base no "
                        "las defina."
                    ),
                    objects=[f"{t.schema}.{t.name}" for t in schema.tables],
                )
            )
        structured = {
            issue["message"]: CatalogWarning(**issue)
            for issue in raw_metadata.get("visibility_issues", [])
        }
        for message in raw_metadata.get("visibility_warnings", []):
            issues.append(
                structured.get(message)
                or CatalogWarning(code="limited_visibility", message=message)
            )
        return issues

    def _build_catalog(
        self, raw_metadata: dict[str, Any], schema: DatabaseSchema
    ) -> Catalog:
        """Arma el catálogo ``scavengr.catalog/v1`` desde los metadatos crudos.

        Las PK, FK e índices salen de las filas crudas, agrupadas por
        ``(schema, table)`` y en el orden de cada restricción; las columnas, del esquema
        normalizado (con el tipo completo). Nunca lleva host, puerto ni usuario.

        Args:
            raw_metadata: Metadatos crudos de la base o de la caché.
            schema: Esquema ya normalizado.

        Returns:
            Catalog: El catálogo, con los mismos avisos que el resultado.
        """
        database = str(self.db_config.get("name", ""))
        keys = {(t.schema or database, t.name) for t in schema.tables}

        pks: dict[tuple[str, str], list[str]] = defaultdict(list)
        for row in sorted(raw_metadata.get("primary_keys", []), key=lambda r: r[3]):
            pks[(row[0], row[1])].append(row[2])

        grouped: dict[tuple[str, str, str], list[tuple[Any, ...]]] = defaultdict(list)
        for row in raw_metadata.get("foreign_keys", []):
            grouped[(row[1], row[2], row[0])].append(tuple(row))
        fks: dict[tuple[str, str], list[ForeignKey]] = defaultdict(list)
        outside: list[str] = []
        for (fk_schema, fk_table, constraint), rows in grouped.items():
            rows.sort(key=lambda r: r[7])
            ref_schema, ref_table = rows[0][4], rows[0][5]
            fks[(fk_schema, fk_table)].append(
                ForeignKey(
                    name=constraint,
                    columns=[r[3] for r in rows],
                    referred_schema=ref_schema,
                    referred_table=ref_table,
                    referred_columns=[r[6] for r in rows],
                )
            )
            if (fk_schema, fk_table) not in keys or (ref_schema, ref_table) not in keys:
                outside.append(f"{fk_schema}.{fk_table} -> {ref_schema}.{ref_table}")

        indexes: dict[tuple[str, str], list[CatalogIndex]] = defaultdict(list)
        for row in raw_metadata.get("indexes", []):
            idx_schema, idx_table, name, method, unique, columns, is_expression = row
            elements = [
                IndexElement(expression=item) if expr else IndexElement(column=item)
                for item, expr in zip(columns, is_expression, strict=True)
            ]
            if elements:
                indexes[(idx_schema, idx_table)].append(
                    CatalogIndex(
                        name=name, unique=bool(unique), method=method, elements=elements
                    )
                )

        tables = []
        for table in schema.tables:
            key = (table.schema or database, table.name)
            tables.append(
                CatalogTable(
                    schema_name=key[0],
                    name=table.name,
                    comment=table.note,
                    columns=[
                        CatalogColumn(
                            name=column.name,
                            position=position,
                            type=column.type,
                            nullable=column.is_nullable,
                            default=column.default,
                            comment=column.note,
                        )
                        for position, column in enumerate(table.columns, start=1)
                    ],
                    primary_key=PrimaryKey(columns=pks[key]) if pks.get(key) else None,
                    foreign_keys=fks.get(key, []),
                    indexes=indexes.get(key, []),
                )
            )

        unextracted = [
            Unextracted(kind=UNEXTRACTED_KINDS.get(label, "other"), name=name)
            for label, name in raw_metadata.get("unextracted", [])
        ]
        warnings = self._scan_issues(raw_metadata, schema)
        summary = _summarize_unextracted(raw_metadata.get("unextracted", []))
        if summary:
            warnings.append(
                CatalogWarning(
                    code="unextracted",
                    message=(
                        f"La base tiene objetos que esta versión no extrae: {summary}."
                    ),
                    objects=[item.name for item in unextracted],
                )
            )
        if outside:
            warnings.append(
                CatalogWarning(
                    code="fk_outside_catalog",
                    message=(
                        f"{len(outside)} FK desde o hacia tablas que no "
                        "están en la extracción (sin permiso para verlas o fuera del "
                        f"alcance): {', '.join(outside)}."
                    ),
                    objects=outside,
                )
            )

        extracted_at = raw_metadata.get("extracted_at")
        return Catalog(
            generator=Generator(version=scavengr.__version__),
            source=Source(engine=self.db_config["type"], database=database),
            extracted_at=(
                datetime.fromisoformat(extracted_at)
                if extracted_at
                else datetime.now(UTC)
            ),
            tables=tables,
            unextracted=unextracted,
            warnings=warnings,
        )

    def _normalize_to_domain_entities(
        self, raw_metadata: dict[str, Any]
    ) -> DatabaseSchema:
        """Normaliza metadatos raw a entidades de dominio.

        Args:
            raw_metadata (Dict[str, Any]): Metadatos en formato raw.

        Returns:
            DatabaseSchema: Esquema normalizado con entidades de dominio.
        """
        logger.info("Normalizando metadatos a entidades de dominio...")

        # Agrupar columnas por tabla
        tables_dict: dict[str, dict[str, Any]] = {}
        for col_data in raw_metadata["columns"]:
            schema_name = col_data[0]
            table_name = col_data[1]
            col_full_table_name = f"{schema_name}.{table_name}"

            if col_full_table_name not in tables_dict:
                tables_dict[col_full_table_name] = {
                    "name": table_name,
                    "schema": schema_name,
                    "columns": [],
                }

            # Crear entidad Column
            # col_data tiene: [0]schema, [1]table, [2]column_name, [3]data_type,
            # [4]max_length, [5]precision, [6]is_nullable, [7]default_value
            column = Column(
                name=col_data[2],
                type=col_data[3],
                is_nullable=(col_data[6] == "YES") if len(col_data) > 6 else True,
                is_pk=False,  # Se actualiza después
                default=col_data[7] if len(col_data) > 7 else None,
            )

            tables_dict[col_full_table_name]["columns"].append(column)

        # Marcar primary keys: (schema, table, column, position). La tabla se busca por
        # (schema, table), nunca solo por su nombre
        # Una PK cuya tabla o columna no es visible no se puede marcar: va al DBML como
        # comentario (N20)
        orphan_primary_keys: dict[str, list[str]] = {}
        for pk_data in sorted(
            raw_metadata["primary_keys"], key=lambda pk: (pk[0], pk[1], pk[3])
        ):
            schema_name, table_name, column_name = pk_data[:3]
            full_name = f"{schema_name}.{table_name}"
            table_info = tables_dict.get(full_name)
            matches = [
                col
                for col in (table_info["columns"] if table_info else [])
                if col.name == column_name
            ]
            for col in matches:
                col.is_pk = True
            if not matches:
                orphan_primary_keys.setdefault(full_name, []).append(column_name)

        # Crear entidades Table
        tables = [
            Table(
                name=table_info["name"],
                columns=table_info["columns"],
                schema=table_info["schema"],
            )
            for table_info in tables_dict.values()
        ]

        # Crear entidades Relationship: una por restricción, con sus columnas en orden.
        # Cada fila es (constraint, schema, table, column, ref_schema, ref_table,
        # ref_column, position); las tablas se identifican por (schema, table).
        grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for fk_data in raw_metadata["foreign_keys"]:
            constraint, schema_name, table_name, column_name = fk_data[:4]
            ref_schema, ref_table, ref_column, position = fk_data[4:8]
            fk_key = (schema_name, table_name, constraint)
            fk = grouped.setdefault(
                fk_key,
                {"to_table": f"{ref_schema}.{ref_table}", "pairs": []},
            )
            fk["pairs"].append((position, column_name, ref_column))

        relationships = []
        for (schema_name, table_name, constraint), fk in grouped.items():
            pairs = sorted(fk["pairs"], key=lambda pair: pair[0])
            columns = [pair[1] for pair in pairs]
            ref_columns = [pair[2] for pair in pairs]
            from_table_full = f"{schema_name}.{table_name}"
            to_table_full = fk["to_table"]

            # Todas las FK quedan en el modelo. Las que DBML no puede escribir (hacia
            # sus
            # propias columnas, o hacia una tabla que no está en la extracción) las
            # escribe comentadas el formatter, y el resultado las avisa.

            relationships.append(
                Relationship(
                    from_table=from_table_full,
                    from_column=columns[0],
                    to_table=to_table_full,
                    to_column=ref_columns[0],
                    columns=columns,
                    ref_columns=ref_columns,
                    constraint_name=constraint,
                )
            )

        # Índices, la misma forma en los tres motores:
        # (schema, table, index, type, is_unique, columns, is_expression)
        indexes = [
            Index(
                schema=schema_name,
                table=table_name,
                name=index_name,
                index_type=index_type,
                unique=bool(is_unique),
                columns=list(columns),
                expressions=[bool(flag) for flag in is_expression],
            )
            for (
                schema_name,
                table_name,
                index_name,
                index_type,
                is_unique,
                columns,
                is_expression,
            ) in raw_metadata["indexes"]
        ]

        # Crear DatabaseSchema
        schema = DatabaseSchema(
            name=self.db_config.get("name", "unknown"),
            tables=tables,
            relationships=relationships,
            indexes=indexes,
            metadata={
                "source_system": self.generation_config.get("source_system", {}),
                "database_info": {
                    "type": self.db_config["type"],
                    "host": self.db_config["host"],
                    "database": self.db_config["name"],
                },
                "extraction_date": datetime.now().isoformat(),
                # Lo que no tiene lugar en las tablas del DBML: el formatter lo escribe
                # comentado (N20, N26)
                "unextracted": [
                    tuple(row) for row in raw_metadata.get("unextracted", [])
                ],
                "orphan_primary_keys": orphan_primary_keys,
            },
        )

        return schema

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
        """Cierra la conexión a la base de datos."""
        if self.connector:
            try:
                self.connector.close()
                logger.info("Conexión cerrada")
            except Exception as e:
                logger.warning(f"Error al cerrar conexión: {str(e)}")
