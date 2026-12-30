"""Caso de uso para generación de informes analíticos.

Este módulo implementa la lógica de aplicación para generar informes analíticos
avanzados desde el catálogo (de un DBML o de un JSON), usando los servicios de
dominio para análisis estadístico y calidad de datos.

Examples:
    >>> from scavengr.application.report import GenerateReport  # doctest: +SKIP
    >>> use_case = GenerateReport()  # doctest: +SKIP
    >>> result = use_case.execute("schema.dbml", "report.xlsx")  # doctest: +SKIP
    >>> print(result.success)  # doctest: +SKIP
    True

Author: Json Rivera
"""

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scavengr.application.catalog_input import read_schema
from scavengr.catalog import Catalog
from scavengr.core.services import StatisticsAnalyzerService
from scavengr.infrastructure.exporters.cell_safety import CellGuard
from scavengr.utils.exceptions import (
    InvalidFormatError,
    MissingDependency,
    ProcessingError,
    ScavengrError,
)

if TYPE_CHECKING:
    from scavengr.rules import RuleSet

logger = logging.getLogger(__name__)


# La hoja del Excel donde va cada parte del análisis, para nombrarla en los avisos
_SHEETS = {
    "calidad_datos": "Calidad de Datos",
    "distribucion_tipos": "Tipos de Datos",
    "seguridad_sensibilidad": "Seguridad",
    "recomendaciones": "Recomendaciones",
    "estructura": "Estructura",
}


@dataclass
class ReportResult:
    """Resultado de la generación de informe analítico.

    Attributes:
        success (bool): Indica si la generación fue exitosa.
        output_path (str): Ruta del archivo generado.
        format (str): Formato del archivo generado (xlsx, json).
        tables_analyzed (int): Número de tablas analizadas.
        columns_analyzed (int): Número de columnas analizadas.
        quality_score (float): Score de calidad general (0-100).
        file_size (int): Tamaño del archivo generado en bytes.
        error_message (Optional[str]): Mensaje de error si la generación falló.
        warnings (List[str]): Los avisos del catálogo que afectan al informe
            (visibilidad incompleta, lo que se perdió al leer el DBML), y las celdas
            del Excel que se neutralizaron para que no se ejecuten (N34).
    """

    success: bool
    output_path: str = ""
    format: str = ""
    tables_analyzed: int = 0
    columns_analyzed: int = 0
    quality_score: float = 0.0
    file_size: int = 0
    error_message: str | None = None
    warnings: list[str] = field(default_factory=list)


class GenerateReport:
    """Caso de uso para generación de informes analíticos avanzados.

    Este caso de uso orquesta la generación de informes analíticos detallados
    que incluyen estadísticas, análisis de calidad y recomendaciones de mejora.

    Args:
        version (Optional[str]): Versión de Scavengr para los metadatos del informe.
            Por defecto, la del paquete instalado.

    Examples:
        >>> use_case = GenerateReport()  # doctest: +SKIP
        >>> result = use_case.execute("schema.dbml", "report.xlsx")  # doctest: +SKIP
        >>> if result.success:  # doctest: +SKIP
        ...     print(f"Informe generado: {result.output_path}")
        ...     print(f"Score de calidad: {result.quality_score}%")
    """

    def __init__(self, version: str | None = None, rules: "RuleSet | None" = None):
        """Inicializar el caso de uso de generación de informes.

        Args:
            version: Versión de Scavengr para los metadatos del informe. Por defecto,
                la del paquete instalado.
            rules: Las reglas de clasificación; por defecto, las incluidas.
        """
        if version is None:
            from scavengr import __version__ as version
        self.version = version
        self.stats_service = StatisticsAnalyzerService(rules)
        self._input_warnings: list[str] = []
        self._output_warnings: list[str] = []

    def run(self, input_path: str | Catalog, output_path: str) -> ReportResult:
        """Genera el informe y lanza los errores en lugar de devolverlos.

        Lo usa ``sg.report``. Args y resultado, como :meth:`execute`.

        Raises:
            InvalidFormatError: Si la salida no es ``.xlsx`` ni ``.json``.
            FileNotFoundError, InputTooLarge, InvalidCatalog, InvalidDBML: Si la
                entrada no se puede leer.
            MissingDependency: Si falta openpyxl para el Excel.
            ProcessingError: Si no se puede escribir, o ante otro fallo.
        """
        try:
            return self._generate(input_path, output_path)
        except ScavengrError:
            raise
        except Exception as e:
            logger.debug("Error generando el informe", exc_info=True)
            raise ProcessingError("la generación del informe", str(e)) from e

    def execute(self, input_path: str | Catalog, output_path: str) -> ReportResult:
        """Ejecutar la generación de informe analítico.

        Args:
            input_path: Ruta del DBML o del catálogo JSON (por la extensión), o el
                catálogo ya leído.
            output_path: Ruta del archivo de salida (xlsx o json).

        Returns:
            ReportResult: Resultado de la operación con estadísticas.

        Los errores no se lanzan: llegan con ``success=False`` y el mensaje en
        ``error_message`` (:meth:`run` los lanza). Solo se aceptan las extensiones
        ``.xlsx`` y ``.json``; con cualquier otra no se escribe nada.
        """
        try:
            return self._generate(input_path, output_path)
        except ScavengrError as e:
            logger.debug(str(e))
            return ReportResult(success=False, error_message=str(e))
        except Exception as e:
            error_msg = f"No se pudo generar el informe: {str(e)}"
            logger.debug(error_msg, exc_info=True)
            return ReportResult(success=False, error_message=error_msg)

    def _generate(self, input_path: str | Catalog, output_path: str) -> ReportResult:
        """El informe; cualquier fallo se lanza."""
        if isinstance(input_path, str):
            logger.info(f"Iniciando generación de informe desde: {input_path}")

        # El formato se decide antes de cualquier trabajo: una extensión que no es
        # .xlsx ni .json no debe terminar en un archivo con otro contenido (N6)
        output_format = self._detect_output_format(output_path)

        # El catálogo (de un DBML o de un JSON) y sus avisos que afectan al informe
        # (A5); un archivo que no existe o no se puede leer dice por qué
        schema, self._input_warnings = read_schema(input_path)

        logger.info("Analizando esquema con estadísticas avanzadas...")
        advanced_stats = self.stats_service.analyze_schema(schema)
        metadata = self._generate_metadata(input_path, output_path)
        self._ensure_output_directory(output_path)
        self._write_report_file(output_path, output_format, metadata, advanced_stats)

        file_size = os.path.getsize(output_path) if os.path.exists(output_path) else 0
        resumen = advanced_stats.get("resumen_general", {})
        calidad = advanced_stats.get("calidad_datos", {})

        logger.info(f"Informe generado: {output_path}")
        logger.info(f"Tablas analizadas: {resumen.get('total_tablas', 0)}")
        logger.info(f"Columnas analizadas: {resumen.get('total_columnas', 0)}")
        logger.info(f"Score de calidad: {calidad.get('score_general', 0)}%")

        return ReportResult(
            success=True,
            output_path=output_path,
            format=output_format,
            tables_analyzed=resumen.get("total_tablas", 0),
            columns_analyzed=resumen.get("total_columnas", 0),
            quality_score=calidad.get("score_general", 0.0),
            file_size=file_size,
            warnings=list(self._input_warnings) + self._output_warnings,
        )

    def _generate_metadata(
        self, input_path: str | Catalog, output_path: str
    ) -> dict[str, Any]:
        """Generar metadatos del informe.

        Args:
            input_path: Ruta del archivo de entrada, o el catálogo (sin archivo de
                origen: ``archivo_origen`` va None).
            output_path: Ruta del archivo de salida.

        Returns:
            Dict con metadatos del informe.
        """
        return {
            "version_scavengr": self.version,
            "fecha_generacion": datetime.now().isoformat(timespec="seconds"),
            "generado_en": str(Path().cwd()),
            "archivo_origen": (
                os.path.abspath(input_path) if isinstance(input_path, str) else None
            ),
            "archivo_salida": os.path.abspath(output_path),
            "usuario": os.getenv("USERNAME") or os.getenv("USER") or "desconocido",
        }

    def _ensure_output_directory(self, output_path: str) -> None:
        """Asegurar que el directorio de salida existe.

        Args:
            output_path: Ruta del archivo de salida.
        """
        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)
            logger.info(f"Directorio creado: {output_dir}")

    def _detect_output_format(self, output_path: str) -> str:
        """Detectar formato de salida basado en la extensión.

        Args:
            output_path: Ruta del archivo de salida.

        Returns:
            Formato detectado ('xlsx' o 'json').

        Raises:
            InvalidFormatError: Si la extensión no es ``.xlsx`` ni ``.json``.
        """
        output_ext = Path(output_path).suffix.lower()
        formats = {".xlsx": "xlsx", ".json": "json"}
        if output_ext not in formats:
            raise InvalidFormatError(output_ext, list(formats))
        return formats[output_ext]

    def _write_report_file(
        self,
        output_path: str,
        format: str,
        metadata: dict[str, Any],
        stats: dict[str, Any],
    ) -> None:
        """Escribir archivo de informe en el formato especificado.

        Args:
            output_path: Ruta del archivo de salida.
            format: Formato de salida ('xlsx' o 'json').
            metadata: Metadatos del informe.
            stats: Estadísticas analizadas.

        Raises:
            MissingDependency: Si falta openpyxl para el Excel.
            ProcessingError: Si no se puede escribir, con la causa.
        """
        try:
            if format == "xlsx":
                self._write_excel_report(output_path, metadata, stats)
            else:
                self._write_json_report(output_path, metadata, stats)
        except ImportError as e:
            # Sin openpyxl no hay .xlsx; escribir JSON con ese nombre sería mentir (N6)
            raise MissingDependency(
                "No se puede generar el Excel: falta openpyxl (pip install openpyxl)"
            ) from e
        except Exception as e:
            raise ProcessingError(
                f"la escritura del informe {output_path}", str(e) or type(e).__name__
            ) from e

    def _write_json_report(
        self, output_path: str, metadata: dict[str, Any], stats: dict[str, Any]
    ) -> None:
        """Escribir informe en formato JSON.

        Args:
            output_path: Ruta del archivo de salida.
            metadata: Metadatos del informe.
            stats: Estadísticas analizadas.
        """
        import json

        report = {"metadatos": metadata, "analisis": stats}

        with open(output_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)

        logger.info(f"Informe JSON generado: {output_path}")

    def _write_excel_report(
        self, output_path: str, metadata: dict[str, Any], stats: dict[str, Any]
    ) -> None:
        """Escribir informe avanzado en formato Excel con múltiples hojas.

        Args:
            output_path: Ruta del archivo de salida.
            metadata: Metadatos del informe.
            stats: Estadísticas analizadas.

        Raises:
            ImportError: Si falta openpyxl.
        """
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        # Los nombres y tipos vienen de la base o del DBML: ni caracteres que Excel
        # no admite ni fórmulas (N34)
        guard = CellGuard(places="hojas")
        metadata = guard.excel_tree(metadata, "Resumen General")
        stats = {
            key: guard.excel_tree(value, _SHEETS.get(key, "Resumen General"))
            for key, value in stats.items()
        }
        wb = Workbook()

        # Estilos reutilizables
        header_font = Font(bold=True, size=14, color="FFFFFF")
        header_fill = PatternFill(
            start_color="366092", end_color="366092", fill_type="solid"
        )
        subheader_font = Font(bold=True, size=12)

        # === HOJA 1: RESUMEN GENERAL ===
        ws_resumen = wb.active
        ws_resumen.title = "Resumen General"

        ws_resumen["A1"] = "📊 INFORME DE ANÁLISIS DE BASE DE DATOS"
        ws_resumen["A1"].font = Font(bold=True, size=18, color="FFFFFF")
        ws_resumen["A1"].fill = PatternFill(
            start_color="1F4E78", end_color="1F4E78", fill_type="solid"
        )
        ws_resumen.merge_cells("A1:C1")

        # Metadatos
        row = 3
        ws_resumen[f"A{row}"] = "Fecha de Generación:"
        ws_resumen[f"B{row}"] = metadata["fecha_generacion"]
        row += 1
        ws_resumen[f"A{row}"] = "Versión Scavengr:"
        ws_resumen[f"B{row}"] = metadata["version_scavengr"]
        row += 1
        ws_resumen[f"A{row}"] = "Usuario:"
        ws_resumen[f"B{row}"] = metadata["usuario"]

        # Resumen General
        row += 2
        resumen = stats["resumen_general"]
        ws_resumen[f"A{row}"] = "MÉTRICAS GENERALES"
        ws_resumen[f"A{row}"].font = subheader_font
        row += 1

        metricas_generales = [
            ("📋 Total de Tablas", resumen["total_tablas"]),
            ("📊 Total de Columnas", resumen["total_columnas"]),
            ("🔗 Total de Relaciones", resumen["total_relaciones"]),
            ("📈 Promedio Columnas/Tabla", resumen["promedio_columnas_por_tabla"]),
            ("🏢 Tablas Maestras", resumen["tablas_maestras"]),
            ("💼 Tablas Transaccionales", resumen["tablas_transaccionales"]),
        ]

        for label, valor in metricas_generales:
            ws_resumen[f"A{row}"] = label
            ws_resumen[f"B{row}"] = valor
            ws_resumen[f"A{row}"].font = Font(bold=True)
            row += 1

        # Score de Calidad
        row += 1
        calidad = stats["calidad_datos"]
        ws_resumen[f"A{row}"] = "SCORE DE CALIDAD"
        ws_resumen[f"A{row}"].font = subheader_font
        row += 1

        ws_resumen[f"A{row}"] = "⭐ Score General"
        ws_resumen[f"B{row}"] = f"{calidad['score_general']}%"
        ws_resumen[f"B{row}"].font = Font(
            bold=True,
            size=14,
            color="FF0000" if calidad["score_general"] < 50 else "00B050",
        )

        ws_resumen.column_dimensions["A"].width = 30
        ws_resumen.column_dimensions["B"].width = 20

        # === HOJA 2: CALIDAD DE DATOS ===
        ws_calidad = wb.create_sheet("Calidad de Datos")
        self._write_quality_sheet(
            ws_calidad, header_font, header_fill, stats["calidad_datos"]
        )

        # === HOJA 3: DISTRIBUCIÓN DE TIPOS ===
        ws_tipos = wb.create_sheet("Tipos de Datos")
        self._write_types_sheet(
            ws_tipos, header_font, header_fill, stats["distribucion_tipos"]
        )

        # === HOJA 4: SEGURIDAD ===
        ws_seguridad = wb.create_sheet("Seguridad")
        self._write_security_sheet(
            ws_seguridad, header_font, header_fill, stats["seguridad_sensibilidad"]
        )

        # === HOJA 5: RECOMENDACIONES ===
        ws_recs = wb.create_sheet("Recomendaciones")
        self._write_recommendations_sheet(
            ws_recs, header_font, header_fill, stats["recomendaciones"]
        )

        # === HOJA 6: ESTRUCTURA (índices y comentarios de cada tabla) ===
        self._write_structure_sheet(
            wb.create_sheet("Estructura"),
            header_font,
            header_fill,
            stats.get("estructura", []),
        )

        guard.workbook(wb)
        self._output_warnings = guard.warnings()
        wb.save(output_path)
        logger.info(f"Informe Excel generado: {output_path}")

    def _write_quality_sheet(
        self, ws: Any, header_font: Any, header_fill: Any, calidad_datos: dict[str, Any]
    ) -> None:
        """Escribir hoja de análisis de calidad de datos."""
        from openpyxl.styles import Font

        ws["A1"] = "ANÁLISIS DE CALIDAD DE DATOS"
        ws["A1"].font = header_font
        ws["A1"].fill = header_fill
        ws.merge_cells("A1:C1")

        row = 3
        dimensiones = [
            ("Completitud", calidad_datos["completitud"]),
            ("Integridad Referencial", calidad_datos["integridad_referencial"]),
            ("Consistencia Nombres", calidad_datos["consistencia_nombres"]),
            ("Documentación", calidad_datos["documentacion"]),
        ]

        for dimension, datos in dimensiones:
            ws[f"A{row}"] = dimension
            ws[f"B{row}"] = f"{datos['score']}%"
            ws[f"A{row}"].font = Font(bold=True)
            row += 1

        ws.column_dimensions["A"].width = 30
        ws.column_dimensions["B"].width = 15

    def _write_types_sheet(
        self,
        ws: Any,
        header_font: Any,
        header_fill: Any,
        distribucion_tipos: dict[str, Any],
    ) -> None:
        """Escribir hoja de distribución de tipos de datos."""
        from openpyxl.styles import Font, PatternFill

        ws["A1"] = "DISTRIBUCIÓN DE TIPOS DE DATOS"
        ws["A1"].font = header_font
        ws["A1"].fill = header_fill
        ws.merge_cells("A1:C1")

        row = 3
        ws[f"A{row}"] = "Tipo de Dato"
        ws[f"B{row}"] = "Cantidad"
        ws[f"C{row}"] = "Porcentaje"
        for col in ["A", "B", "C"]:
            ws[f"{col}{row}"].font = Font(bold=True)
            ws[f"{col}{row}"].fill = PatternFill(
                start_color="D9E1F2", end_color="D9E1F2", fill_type="solid"
            )
        row += 1

        total_count = sum(
            item["cantidad"] for item in distribucion_tipos.get("top_10_tipos", [])
        )
        for item in distribucion_tipos.get("top_10_tipos", []):
            ws[f"A{row}"] = item["tipo"]
            ws[f"B{row}"] = item["cantidad"]
            percentage = (
                (item["cantidad"] / total_count * 100) if total_count > 0 else 0
            )
            ws[f"C{row}"] = f"{percentage:.1f}%"
            row += 1

        ws.column_dimensions["A"].width = 25
        ws.column_dimensions["B"].width = 12
        ws.column_dimensions["C"].width = 15

    def _write_security_sheet(
        self,
        ws: Any,
        header_font: Any,
        header_fill: Any,
        seguridad_datos: dict[str, Any],
    ) -> None:
        """Escribir hoja de análisis de seguridad y sensibilidad."""
        from openpyxl.styles import Font

        ws["A1"] = "ANÁLISIS DE SEGURIDAD Y SENSIBILIDAD"
        ws["A1"].font = header_font
        ws["A1"].fill = header_fill
        ws.merge_cells("A1:C1")

        row = 3
        ws[f"A{row}"] = "Nivel"
        ws[f"B{row}"] = "Cantidad"
        ws[f"C{row}"] = "Porcentaje"
        for col in ["A", "B", "C"]:
            ws[f"{col}{row}"].font = Font(bold=True)
        row += 1

        for nivel, datos in seguridad_datos.get(
            "distribucion_sensibilidad", {}
        ).items():
            ws[f"A{row}"] = nivel
            ws[f"B{row}"] = datos.get("cantidad", 0)
            ws[f"C{row}"] = f"{datos.get('porcentaje', 0)}%"
            row += 1

        row += 1
        ws[f"A{row}"] = "Confianza"
        ws[f"B{row}"] = "Cantidad"
        for col in ["A", "B"]:
            ws[f"{col}{row}"].font = Font(bold=True)
        row += 1
        for etiqueta, cantidad in seguridad_datos.get(
            "distribucion_confianza", {}
        ).items():
            ws[f"A{row}"] = etiqueta
            ws[f"B{row}"] = cantidad
            row += 1

        for titulo, clave in (
            ("COLUMNAS SENSIBLES (MEDIO O MÁS)", "columnas_sensibles"),
            ("POR REVISAR: NOMBRES QUE NO SE ENTIENDEN (CONFIANZA BAJA)", "revisar"),
        ):
            row += 1
            ws[f"A{row}"] = titulo
            ws[f"A{row}"].font = Font(bold=True)
            row += 1
            cabecera = ["Tabla", "Columna", "Nivel", "Confianza", "Explicación"]
            for n, texto in enumerate(cabecera, 1):
                ws.cell(row=row, column=n, value=texto).font = Font(bold=True)
            row += 1
            filas = seguridad_datos.get(clave, [])
            for detalle in filas:
                valores = [
                    detalle.get("tabla"),
                    detalle.get("columna"),
                    detalle.get("nivel"),
                    f"{detalle.get('confianza')} "
                    f"({detalle.get('confianza_valor', 0):.2f})",
                    detalle.get("explicacion"),
                ]
                for n, valor in enumerate(valores, 1):
                    ws.cell(row=row, column=n, value=valor)
                row += 1
            if not filas:
                ws.cell(row=row, column=1, value="-")
                row += 1
        ws.column_dimensions["E"].width = 80

    def _write_structure_sheet(
        self,
        ws: Any,
        header_font: Any,
        header_fill: Any,
        estructura: list[dict[str, Any]],
    ) -> None:
        """Escribir hoja con el tipo, el comentario y los índices de cada tabla: una
        fila por índice; una tabla sin índices, en una fila con ``-``."""
        from openpyxl.styles import Font

        ws["A1"] = "ESTRUCTURA: ÍNDICES Y COMENTARIOS"
        ws["A1"].font = header_font
        ws["A1"].fill = header_fill
        ws.merge_cells("A1:H1")

        row = 3
        headers = [
            "Tabla",
            "Tipo",
            "Comentario",
            "Índice",
            "Único",
            "Método",
            "Elementos",
            "Incluye",
        ]
        for col, header in enumerate(headers, 1):
            ws.cell(row=row, column=col, value=header).font = Font(bold=True)
        row += 1

        for tabla in estructura:
            for index in tabla.get("indices") or [None]:
                valores = [
                    tabla.get("tabla"),
                    tabla.get("tipo"),
                    tabla.get("comentario") or "-",
                ]
                if index is None:
                    valores += ["-", "-", "-", "-", "-"]
                else:
                    valores += [
                        index.get("nombre") or "sin nombre",
                        "sí" if index.get("unico") else "no",
                        index.get("metodo") or "-",
                        ", ".join(index.get("elementos") or []),
                        ", ".join(index.get("incluye") or []) or "-",
                    ]
                for col, valor in enumerate(valores, 1):
                    ws.cell(row=row, column=col, value=valor)
                row += 1

        anchos = (28, 18, 40, 30, 8, 10, 40, 20)
        for letra, ancho in zip("ABCDEFGH", anchos, strict=True):
            ws.column_dimensions[letra].width = ancho

    def _write_recommendations_sheet(
        self,
        ws: Any,
        header_font: Any,
        header_fill: Any,
        recomendaciones: list[dict[str, Any]],
    ) -> None:
        """Escribir hoja de recomendaciones de mejora."""
        from openpyxl.styles import Font

        ws["A1"] = "RECOMENDACIONES DE MEJORA"
        ws["A1"].font = header_font
        ws["A1"].fill = header_fill
        ws.merge_cells("A1:D1")

        row = 3
        ws[f"A{row}"] = "Prioridad"
        ws[f"B{row}"] = "Categoría"
        ws[f"C{row}"] = "Recomendación"
        ws[f"D{row}"] = "Tablas Afectadas"
        for col in ["A", "B", "C", "D"]:
            ws[f"{col}{row}"].font = Font(bold=True)
        row += 1

        for rec in recomendaciones:
            ws[f"A{row}"] = rec.get("prioridad", "")
            ws[f"B{row}"] = rec.get("categoria", "")
            ws[f"C{row}"] = rec.get("recomendacion", "")
            tablas_afectadas = rec.get("tablas_afectadas", [])
            ws[f"D{row}"] = ", ".join(tablas_afectadas[:3]) if tablas_afectadas else "-"

            # Color según prioridad
            if rec.get("prioridad") == "CRÍTICA":
                ws[f"A{row}"].font = Font(color="FF0000", bold=True)
            elif rec.get("prioridad") == "ALTA":
                ws[f"A{row}"].font = Font(color="FFC000", bold=True)

            row += 1

        ws.column_dimensions["A"].width = 12
        ws.column_dimensions["B"].width = 20
        ws.column_dimensions["C"].width = 50
        ws.column_dimensions["D"].width = 30
