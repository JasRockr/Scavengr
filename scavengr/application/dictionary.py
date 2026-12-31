"""Caso de uso para generación de diccionarios de datos.

Este módulo implementa la lógica de aplicación para generar diccionarios de datos
desde el catálogo (de un DBML o de un JSON ``scavengr.catalog/v2``), usando los
servicios de dominio para inferencia de regex, máscaras y criterios de calidad.

Examples:
    >>> from scavengr.application.dictionary import GenerateDictionary  # doctest: +SKIP
    >>> use_case = GenerateDictionary()  # doctest: +SKIP
    >>> result = use_case.execute(  # doctest: +SKIP
    ...     "schema.dbml", "dictionary.xlsx", "excel"
    ... )
    >>> print(result.success)  # doctest: +SKIP
    True

Author: Json Rivera
"""

import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from scavengr.application.catalog_input import read_schema
from scavengr.catalog import Catalog
from scavengr.core.entities import Column, DatabaseSchema, Relationship, Table
from scavengr.core.services import (
    DescriptionGeneratorService,
    ExampleGeneratorService,
    MaskGeneratorService,
    ModuleClassifierService,
    ObservationGeneratorService,
    QualityCriteriaService,
    RegexInferenceService,
    RelationshipAnalyzer,
    SensitivityAnalyzerService,
)
from scavengr.infrastructure.exporters import OutputWriter
from scavengr.utils.exceptions import ProcessingError, ScavengrError

if TYPE_CHECKING:
    from scavengr.rules import RuleSet

logger = logging.getLogger(__name__)


@dataclass
class DictionaryResult:
    """Resultado de la generación del diccionario.

    Attributes:
        success (bool): Indica si la generación fue exitosa.
        output_path (str): Ruta del archivo generado.
        entries_count (int): Número de entradas generadas.
        format (str): Formato del archivo generado.
        file_size (int): Tamaño del archivo en bytes.
        error_message (Optional[str]): Mensaje de error si la generación falló.
        warnings (List[str]): Los avisos del catálogo que afectan al diccionario
            (visibilidad incompleta, lo que se perdió al leer el DBML); los campos que
            no se pudieron calcular y quedaron vacíos, agrupados por campo y error,
            con las columnas afectadas; y las celdas que se neutralizaron para que
            una hoja de cálculo no las ejecute (N34).
        sensitivity_counts (Dict[str, int]): Cuántas columnas quedaron en cada nivel de
            sensibilidad (``CRÍTICO``, ``ALTO``, ``MEDIO``, ``BAJO``).
        confidence_counts (Dict[str, int]): Cuántas quedaron con cada confianza
            (``alta``, ``media``, ``baja``); las de confianza baja conviene revisarlas
            a mano.
    """

    success: bool
    output_path: str = ""
    entries_count: int = 0
    format: str = ""
    file_size: int = 0
    error_message: str | None = None
    warnings: list[str] = field(default_factory=list)
    sensitivity_counts: dict[str, int] = field(default_factory=dict)
    confidence_counts: dict[str, int] = field(default_factory=dict)


class GenerateDictionary:
    """Caso de uso para generar diccionarios de datos.

    Orquesta el proceso completo de:
    1. Lectura del catálogo (DBML o JSON)
    2. Inferencia de regex y máscaras usando servicios de dominio
    3. Generación de criterios de calidad
    4. Análisis de relaciones
    5. Exportación a formato deseado (Excel, CSV, JSON)

    Args:
        config (Optional[Dict[str, Any]]): Configuración adicional.

    Examples:
        >>> use_case = GenerateDictionary()  # doctest: +SKIP
        >>> result = use_case.execute(  # doctest: +SKIP
        ...     input_path="schema.dbml",
        ...     output_path="dict.xlsx",
        ...     output_format="excel"
        ... )
        >>> if result.success:  # doctest: +SKIP
        ...     print(f"Generado: {result.entries_count} entradas")
    """

    def __init__(
        self, config: dict[str, Any] | None = None, rules: "RuleSet | None" = None
    ):
        """Inicializa el caso de uso.

        Args:
            config (Optional[Dict[str, Any]]): Configuración opcional.
            rules: Las reglas de clasificación; por defecto, las incluidas.
        """
        self._input_warnings: list[str] = []
        self._output_warnings: list[str] = []
        self.config = config or {}

        # Inicializar servicios de dominio
        country_code = self.config.get("country_code", "CO")
        default_module = self.config.get("default_module", "General")

        self.regex_service = RegexInferenceService(country_code)
        self.mask_service = MaskGeneratorService()
        self.quality_service = QualityCriteriaService()
        self.relationship_analyzer = RelationshipAnalyzer()
        # Estado de la generación en curso (N16)
        self._field_errors: dict[tuple[str, str], list[str]] = {}
        self._current_column = ""
        self.example_service = ExampleGeneratorService()
        self.module_service = ModuleClassifierService(default_module)
        self.sensitivity_service = SensitivityAnalyzerService(rules)
        self.observation_service = ObservationGeneratorService()
        self.description_service = DescriptionGeneratorService()

    def run(
        self,
        input_path: str | Catalog,
        output_path: str,
        output_format: str = "excel",
    ) -> DictionaryResult:
        """Genera el diccionario y lanza los errores en lugar de devolverlos.

        Lo usa ``sg.dictionary``. Args y resultado, como :meth:`execute`.

        Raises:
            FileNotFoundError, InputTooLarge, InvalidCatalog, InvalidDBML: Si la
                entrada no se puede leer.
            InvalidFormatError: Si el formato no es excel, csv ni json.
            NotWritable: Si no se puede escribir en la carpeta de salida.
            MissingDependency: Si falta openpyxl para el Excel.
            ProcessingError: Si falla la escritura, o ante otro fallo.
        """
        try:
            return self._generate(input_path, output_path, output_format)
        except ScavengrError:
            raise
        except Exception as e:
            logger.debug("Error generando diccionario", exc_info=True)
            raise ProcessingError("la generación del diccionario", str(e)) from e

    def execute(
        self,
        input_path: str | Catalog,
        output_path: str,
        output_format: str = "excel",
    ) -> DictionaryResult:
        """Ejecuta la generación del diccionario de datos.

        Args:
            input_path: Ruta del DBML o del catálogo JSON (por la extensión), o el
                catálogo ya leído.
            output_path (str): Ruta del archivo de salida.
            output_format (str): Formato de salida ('excel', 'csv', 'json').

        Returns:
            DictionaryResult: Resultado de la operación. Los errores (archivo que no
            existe, formato no soportado, fallo al escribir) no se lanzan: llegan con
            ``success=False`` y el mensaje en ``error_message`` (:meth:`run` los
            lanza).
        """
        try:
            return self._generate(input_path, output_path, output_format)
        except Exception as e:
            logger.debug("Error generando diccionario", exc_info=True)

            return DictionaryResult(success=False, error_message=str(e))

    def _generate(
        self, input_path: str | Catalog, output_path: str, output_format: str
    ) -> DictionaryResult:
        """El diccionario; cualquier fallo se lanza."""
        if isinstance(input_path, str):
            logger.info(f"Generando diccionario desde: {input_path}")
        logger.debug(f"Formato de salida: {output_format.upper()}")
        logger.debug(f"Archivo destino: {output_path}")

        # Pasos 1 y 2: el catálogo (de un DBML o de un JSON) y sus avisos que
        # afectan al diccionario (A5)
        logger.debug("Pasos 1 y 2: leyendo el catálogo...")
        schema, self._input_warnings = read_schema(input_path)
        logger.debug(f"Catálogo leído: {len(schema.tables)} tablas")

        # Paso 3: Generar entradas del diccionario
        logger.debug("Paso 3: Generando entradas del diccionario...")
        entries = self._generate_dictionary_entries(schema)
        logger.debug(f"Diccionario generado: {len(entries)} entradas procesadas")

        # Paso 4: Exportar a formato deseado
        logger.debug(f"Paso 4: Exportando a formato {output_format.upper()}...")
        self._export_dictionary(entries, output_path, output_format)

        # Paso 5: Construir resultado
        file_size = os.path.getsize(output_path)

        result = DictionaryResult(
            success=True,
            output_path=output_path,
            entries_count=len(entries),
            format=output_format,
            file_size=file_size,
            warnings=list(self._input_warnings)
            + self._field_warnings()
            + self._output_warnings,
            sensitivity_counts={
                nivel: sum(1 for e in entries if e.get("SENSIBILIDAD") == nivel)
                for nivel in ("CRÍTICO", "ALTO", "MEDIO", "BAJO")
            },
            confidence_counts={
                etiqueta: sum(1 for e in entries if e.get("CONFIANZA") == etiqueta)
                for etiqueta in ("alta", "media", "baja")
            },
        )

        logger.info(
            f"Diccionario generado: "
            f"{result.entries_count} entradas en formato {output_format}"
        )

        return result

    def _generate_dictionary_entries(
        self, schema: DatabaseSchema
    ) -> list[dict[str, Any]]:
        """Genera entradas del diccionario desde el esquema.

        Args:
            schema (DatabaseSchema): Esquema de base de datos.

        Returns:
            List[Dict[str, Any]]: Lista de entradas del diccionario.
        """
        logger.info("Generando entradas del diccionario...")

        entries = []
        # Fallos por (campo, error) -> columnas afectadas (N16)
        self._field_errors = {}

        # Mapa tabla.columna -> relación de esa columna. En una FK compuesta, cada
        # columna recibe la relación con su columna destino (la de su misma posición)
        relationships_map = {}
        for rel in schema.relationships:
            for column_name, ref_column in rel.column_pairs():
                relationships_map[f"{rel.from_table}.{column_name}"] = Relationship(
                    from_table=rel.from_table,
                    from_column=column_name,
                    to_table=rel.to_table,
                    to_column=ref_column,
                    relationship_type=rel.relationship_type,
                    constraint_name=rel.constraint_name,
                )

        # Procesar cada tabla
        for table in schema.tables:
            # Procesar cada columna
            for column in table.columns:
                self._current_column = f"{table.name}.{column.name}"
                entry = self._generate_column_entry(
                    table,
                    column,
                    relationships_map.get(f"{table.name}.{column.name}"),
                    schema,
                )
                entries.append(entry)

        logger.info(f"Generadas {len(entries)} entradas")

        return entries

    def _generate_column_entry(
        self,
        table: Table,
        column: Column,
        relationship: Any | None,
        schema: DatabaseSchema,
    ) -> dict[str, Any]:
        """Genera una entrada de diccionario para una columna.

        Args:
            table (Table): Tabla que contiene la columna.
            column (Column): Columna a procesar.
            relationship (Optional[Any]): Relación asociada si existe.
            schema (DatabaseSchema): Esquema completo para metadata.

        Returns:
            Dict[str, Any]: Entrada del diccionario.
        """
        # Inferir regex y máscara usando servicios del dominio
        regex = self.regex_service.infer_regex(column.type, column.name)
        mask = self._infer_mask(column.type, column.name, regex)

        # Criterios de calidad y tipo de relación
        criteria = self._generate_quality_criteria(column, relationship, regex)
        rel_type = self._get_relationship_type(column, relationship, table.name)

        clasificacion = self.sensitivity_service.classify(
            column.name, table.name, column.type, column.sample
        )

        # Construir entrada con la estructura requerida
        entry = {
            "TABLA": table.name,
            "NOMBRE_DATO": column.name,
            "TIPO_DE_DATO": (column.type or "").upper(),
            "LONGITUD": self._extract_length(column.type),
            "DESCRIPCION": self._generate_description(
                column, relationship, table.is_master
            ),
            "REGEX": regex or "",
            "MASCARA": mask,
            "CRITERIOS_CALIDAD": criteria,
            "TABLA_MAESTRA": (
                relationship.to_table if relationship else column.ref_table
            ),
            "CAMPO_MAESTRO": (
                relationship.to_column if relationship else column.ref_column
            ),
            "TIPO_RELACION": rel_type,
            "ES_MAESTRA": bool(table.is_master),
            "ES_PK": bool(column.is_pk),
            "ES_NULLABLE": bool(column.is_nullable),
            "EJEMPLOS_VALIDOS": self.example_service.generate_example(
                column.type, column.name, mask
            ),
            # Normalizar FUENTE_CAPTURA: si es un dict, tomar el campo 'name'
            "FUENTE_CAPTURA": (
                self.config.get("source_system", {}).get("name", "Sistema Origen")
                if isinstance(self.config.get("source_system"), dict)
                else (self.config.get("source_system") or "Sistema Origen")
            ),
            "MODULO": self.module_service.classify_module(table.name),
            "SENSIBILIDAD": clasificacion.level,
            "CONFIANZA": clasificacion.confidence_label,
            "EXPLICACION_SENSIBILIDAD": clasificacion.explanation,
            "OBSERVACIONES": self._observations(table, column, relationship),
        }

        return entry

    def _observations(
        self, table: Table, column: Column, relationship: Any | None
    ) -> str:
        """Las observaciones del servicio, más los índices que incluyen la columna y
        el comentario de la tabla (A5: ninguno se pierde en el diccionario)."""
        observation = self.observation_service.generate_observation(
            column, relationship
        )
        notes = _structure_notes(table, column)
        if not notes:
            return observation
        if observation == "Sin observaciones especiales":
            return " | ".join(notes)
        return " | ".join([observation, *notes])

    # ---------------- Helper methods para estructura del diccionario ----------------
    def _generate_description(
        self, column: Column, relationship: Any | None, is_master: bool
    ) -> str:
        """Genera una descripción inteligente para la columna usando
        DescriptionGeneratorService.

        Args:
            column (Column): Columna a describir.
            relationship (Optional[Any]): Relación asociada si existe.
            is_master (bool): Si la tabla es maestra.

        Returns:
            str: Descripción inteligente generada.
        """
        return self.description_service.generate_description(
            column, relationship, is_master
        )

    def _field_or_warn(self, label: str, compute: Callable[[], str]) -> str:
        """Calcula un campo; si el servicio falla, lo deja vacío y lo registra (N16).

        Un fallo nunca deja el campo vacío en silencio: queda en
        ``DictionaryResult.warnings`` con las columnas afectadas y el error.
        """
        try:
            return compute()
        except Exception as e:
            logger.debug(
                f"Fallo calculando {label} de {self._current_column}", exc_info=True
            )
            key = (label, f"{type(e).__name__}: {e}")
            self._field_errors.setdefault(key, []).append(self._current_column)
            return ""

    def _field_warnings(self) -> list[str]:
        """Un aviso por cada combinación de campo y error."""
        warnings = []
        for (label, error), columns in self._field_errors.items():
            shown = ", ".join(columns[:10]) + (
                f" y {len(columns) - 10} más" if len(columns) > 10 else ""
            )
            noun = "columna" if len(columns) == 1 else "columnas"
            warnings.append(
                f"No se pudo calcular {label} de {len(columns)} {noun} ({shown}): "
                f"{error}. "
                "Ese campo quedó vacío en el diccionario."
            )
        return warnings

    def _infer_mask(self, data_type: str, field_name: str, regex: str | None) -> str:
        """Máscara con MaskGeneratorService; un fallo se avisa (N16)."""
        return self._field_or_warn(
            "la máscara",
            lambda: self.mask_service.generate_mask(data_type, field_name, regex),
        )

    def _generate_quality_criteria(
        self, column: Column, relationship: Any | None, regex: str | None
    ) -> str:
        """Criterios con QualityCriteriaService; un fallo se avisa (N16)."""
        return self._field_or_warn(
            "los criterios de calidad",
            lambda: self.quality_service.generate_criteria(column, relationship, regex),
        )

    def _get_relationship_type(
        self,
        column: Column,
        relationship: Any | None,
        current_table: str | None = None,
    ) -> str:
        """Tipo de relación con RelationshipAnalyzer; un fallo se avisa (N16)."""
        return self._field_or_warn(
            "el tipo de relación",
            lambda: self.relationship_analyzer.analyze_relationship(
                column, relationship, current_table or ""
            ),
        )

    def _extract_length(self, data_type: str) -> str:
        """Extrae la longitud de un tipo de dato.

        Args:
            data_type (str): Tipo de dato (ej: "varchar(50)").

        Returns:
            str: Longitud extraída o cadena vacía.
        """
        import re

        match = re.search(r"\((\d+)\)", data_type)
        return match.group(1) if match else ""

    def _export_dictionary(
        self, entries: list[dict[str, Any]], output_path: str, output_format: str
    ) -> None:
        """Exporta el diccionario al formato deseado.

        Args:
            entries (List[Dict[str, Any]]): Entradas del diccionario.
            output_path (str): Ruta del archivo de salida.
            output_format (str): Formato de salida.
        """
        logger.info(f"Exportando a formato {output_format}...")

        # Crear directorio si no existe
        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)

        # Exportar usando OutputWriter
        writer = OutputWriter(output_path, output_format)
        writer.write(entries)
        self._output_warnings = writer.warnings

        logger.info(f"Diccionario exportado: {output_path}")


def _mentions(expression: str, column: str) -> bool:
    """True si la expresión nombra la columna como identificador (``lower(email)``
    nombra ``email``; ``lower(email2)`` no)."""
    return (
        re.search(
            rf'(?<![\w."]){re.escape(column)}(?![\w"])|"{re.escape(column)}"',
            expression,
            re.IGNORECASE,
        )
        is not None
    )


def _structure_notes(table: Table, column: Column) -> list[str]:
    """Los índices de la tabla que incluyen la columna (por nombre, por una expresión
    que la nombra o en el ``INCLUDE``) y el comentario de la tabla."""
    notes = []
    for index in table.indexes:
        name = index.name or "sin nombre"
        in_key = any(
            _mentions(element, column.name) if is_expression else element == column.name
            for element, is_expression in zip(
                index.columns, index.expressions, strict=True
            )
        )
        if in_key:
            unique = " único" if index.unique else ""
            notes.append(f"🗂 Índice{unique} {name} ({', '.join(index.columns)})")
        elif column.name in index.include:
            notes.append(f"🗂 Incluida en el índice {name}")
    if table.comment:
        notes.append(f"📋 Tabla: {table.comment}")
    return notes
