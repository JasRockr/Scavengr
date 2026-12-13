#!/usr/bin/env python3
"""
Scavengr CLI - "Descubre lo que tus bases esconden."
===============================================

CLI principal para Scavengr, proporciona comandos intuitivos para:
- Inicializar configuración del entorno
- Extraer metadatos de bases de datos
- Validar archivos DBML
- Generar diccionarios de datos
- Crear informes de análisis

Comandos disponibles (orden lógico de uso):
- scavengr init [--global]                    # configurar entorno inicial
- scavengr extract -o <output>                # extraer metadatos y generar DBML
- scavengr validate -i <dbml>                 # validar DBML existente
- scavengr dictionary -i <dbml> -o <output>   # exportar diccionario
- scavengr report -i <dbml> -o <output>       # generar informe analítico
- scavengr cache info | clear                 # ver o vaciar la caché de metadatos

Author: Json Rivera
Date: 2025-10-09
"""

import argparse
import logging
import os
import sys
import textwrap
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# Importar versión dinámica de setuptools-scm
try:
    from scavengr._version import __version__
except ImportError:
    __version__ = "unknown"

# Importar utilidades centralizadas
from scavengr.utils import (
    ColorFormatter,
    Commands,
    ConfigError,
    Formats,
    ProcessingError,
    supports_color,
    validate_file_exists,
    validate_input_file_format,
    validate_output_format,
    validate_write_permissions,
)

logger = logging.getLogger(__name__)

# Con --verbose, los logs de la librería salen con fecha, nivel y módulo
VERBOSE_LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


# ===================================================================
# FORMATTER PERSONALIZADO PARA HELP CON EJEMPLOS
# ===================================================================


class ScavengrHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Formatter personalizado que soporta ejemplos en el help."""

    pass


# ===================================================================
# SALIDA A CONSOLA
# ===================================================================


class Console:
    """Salida de la CLI para la persona que la usa.

    Los resultados van a stdout y los avisos y errores a stderr, cada mensaje una sola
    vez. El color se decide por stream con `supports_color` (``NO_COLOR``,
    ``FORCE_COLOR``, ``SCAVENGR_FORCE_COLOR`` y si hay terminal).
    """

    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

    def __init__(self, color_out: bool = False, color_err: bool = False) -> None:
        self.color_out = color_out
        self.color_err = color_err

    def _write(self, stream: Any, text: str, style: str, color: bool) -> None:
        stream.write(f"{style}{text}{self.RESET}\n" if color and style else f"{text}\n")
        stream.flush()

    def info(self, message: str) -> None:
        """Mensaje informativo (stdout, sin color)."""
        self._write(sys.stdout, message, "", self.color_out)

    def success(self, message: str) -> None:
        """Resultado de un comando que terminó bien (stdout, en verde)."""
        self._write(sys.stdout, message, self.GREEN, self.color_out)

    def warning(self, message: str) -> None:
        """Aviso que no detiene el comando (stderr, en amarillo)."""
        self._write(sys.stderr, f"Aviso: {message}", self.YELLOW, self.color_err)

    def security(self, messages: List[str]) -> None:
        """Avisos de seguridad en un recuadro (stderr), para que no se pierdan.

        Solo usa caracteres ASCII en el marco, así se ve igual en cualquier consola.
        """
        width = 76
        border = "+" + "=" * (width + 2) + "+"
        lines = [border, f"| {'AVISO DE SEGURIDAD':<{width}} |", f"| {'':<{width}} |"]
        for index, message in enumerate(messages):
            if index:
                lines.append(f"| {'':<{width}} |")
            for chunk in textwrap.wrap(message, width) or [""]:
                lines.append(f"| {chunk:<{width}} |")
        lines.append(border)
        for line in lines:
            self._write(sys.stderr, line, self.BOLD + self.RED, self.color_err)

    def error(self, message: str) -> None:
        """Error (stderr, en rojo)."""
        self._write(
            sys.stderr, f"Error: {message.rstrip()}", self.BOLD + self.RED, self.color_err
        )


class _ConsoleLogHandler(logging.Handler):
    """Lleva los avisos y errores de la librería a la consola, con el mismo formato."""

    def __init__(self, console: Console) -> None:
        super().__init__(level=logging.WARNING)
        self.console = console

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            if record.levelno >= logging.ERROR:
                self.console.error(message)
            else:
                self.console.warning(message)
        except Exception:
            self.handleError(record)


def _configure_logging(verbose: bool, console: Console) -> None:
    """Conecta los logs del paquete `scavengr` a la consola.

    Sin --verbose solo se muestran avisos y errores, como mensajes de la CLI. Con
    --verbose sale todo, con fecha, nivel y módulo, por stderr.
    """
    package = logging.getLogger("scavengr")
    for old in [h for h in package.handlers if getattr(h, "_scavengr_cli", False)]:
        package.removeHandler(old)

    handler: logging.Handler
    if verbose:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(
            ColorFormatter(fmt=VERBOSE_LOG_FORMAT, use_color=console.color_err)
        )
        handler.setLevel(logging.DEBUG)
        package.setLevel(logging.DEBUG)
    else:
        handler = _ConsoleLogHandler(console)
        package.setLevel(logging.WARNING)
    setattr(handler, "_scavengr_cli", True)  # marca para reemplazarlo en otra ejecución
    package.addHandler(handler)


def _ensure_encodable_streams() -> None:
    """En una consola que no es UTF-8 (cp1252 en Windows), reemplaza lo que no se puede
    escribir en lugar de abortar con UnicodeEncodeError (N2)."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass


# ===================================================================
# CLASE PRINCIPAL DEL CLI
# ===================================================================


def _plural(count: int, singular: str, plural: str) -> str:
    """``1 tabla`` / ``2 tablas``."""
    return f"{count} {singular if count == 1 else plural}"


def _size(size_bytes: int) -> str:
    """``1.2 KB`` / ``3.4 MB``."""
    if size_bytes < 1024:
        return f"{size_bytes} bytes"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def _describe_entry(entry: Dict[str, Any]) -> str:
    """Una línea por entrada de la caché: base, antigüedad y estado."""
    db = entry.get("db")
    if db:
        port = f":{db['port']}" if db.get("port") else ""
        user = f" ({db['user']})" if db.get("user") else ""
        name = f"{db.get('type')} {db.get('host')}{port}/{db.get('name')}{user}"
    else:
        name = entry.get("format") or Path(entry["path"]).name
    age = entry.get("age_hours")
    if age is None:
        when = "fecha desconocida"
    elif age < 1:
        when = f"hace {max(1, round(age * 60))} min"
    else:
        when = f"hace {round(age)} h"
    state = "vigente" if entry.get("is_valid") else "vencida"
    return f"{name}  {when}  {state}  {_size(entry['size_bytes'])}"


def _legacy_cache() -> Optional[Any]:
    """La caché de versiones anteriores (``.scavengr_cache/`` en el directorio actual)."""
    from scavengr.infrastructure.cache import MetadataCache

    path = Path.cwd() / ".scavengr_cache"
    if not path.is_dir():
        return None
    return MetadataCache(cache_dir=str(path))


def _remove_if_empty(path: Path) -> None:
    try:
        path.rmdir()
    except OSError:
        pass  # quedan archivos que no son de la caché: no se tocan


class ScavengrCLI:
    """Clase principal del CLI de Scavengr"""

    def __init__(self, console: Optional[Console] = None) -> None:
        self.version: str = __version__
        self.console: Console = console or Console()

    def _fail(self, message: str) -> bool:
        """Muestra un error y deja el detalle (traza) para --verbose."""
        self.console.error(message)
        logger.debug("Detalle del error", exc_info=True)
        return False

    def extract_command(self, args: argparse.Namespace) -> bool:
        """Comando para extraer metadatos y generar DBML usando caso de uso."""
        from scavengr.config.env_config import EnvConfigManager

        try:
            env_manager: EnvConfigManager = EnvConfigManager(
                getattr(args, "env_file", None)
            )
        except Exception as e:
            return self._fail(str(e))

        if env_manager.loaded_files:
            self.console.info(
                f"Configuración cargada desde: {', '.join(env_manager.loaded_files)}"
            )
        else:
            self.console.info("Configuración: variables del proceso (no hay archivos .env)")

        try:
            validation: Dict[str, Any] = env_manager.validate_config()
            if not validation["valid"]:
                for issue in validation["issues"]:
                    self.console.error(issue)
                if not env_manager.loaded_files:
                    self.console.info(
                        "Crea un archivo de configuración con 'scavengr init' "
                        "o indica uno con --env-file."
                    )
                return False

            for warning in validation["warnings"]:
                self.console.warning(warning)

            db_config: Dict[str, Any] = env_manager.get_db_config()
            generation_config: Dict[str, Any] = env_manager.get_generation_config()
        except ConfigError as e:
            return self._fail(str(e))

        logger.debug(f"Sistema: {generation_config['source_system']['name']}")

        # Determinar archivo de salida
        output_file: str = (
            args.output or f"{generation_config['file_prefix']}_extracted.dbml"
        )

        # Validar flags de cache
        use_cache: bool = getattr(args, "cache", False)
        force_refresh: bool = getattr(args, "force_refresh", False)

        if force_refresh and not use_cache:
            self.console.warning("--force-refresh requiere --cache; se activa la caché.")
            use_cache = True

        if use_cache:
            self.console.info(
                "Caché activada: se descarta la guardada y se vuelve a leer la base"
                if force_refresh
                else "Caché activada (24 horas)"
            )

        port = f":{db_config['port']}" if db_config.get("port") else ""
        # Con --cache puede no haber conexión; el resultado dice de dónde salió
        self.console.info(
            f"Base de datos: {db_config['type']} en {db_config['host']}{port}"
        )

        try:
            from scavengr.application import ExtractionResult, ExtractMetadata

            use_case: ExtractMetadata = ExtractMetadata(
                db_config,
                generation_config,
                use_cache=use_cache,
                force_refresh=force_refresh,
            )
            result: ExtractionResult = use_case.execute(output_file)
        except Exception as e:
            return self._fail(f"La extracción falló: {e}")

        if not result.success:
            return self._fail(result.error_message or "La extracción falló")

        if result.read_only_session:
            self.console.info(
                "Sesión de solo lectura: Scavengr no puede modificar la base."
            )

        # Lo que no se pudo ver se dice siempre, antes del resumen (C3, N11)
        for warning in result.warnings:
            self.console.warning(warning)

        origen = ", desde la caché" if result.from_cache else ""
        self.console.success(
            f"DBML generado: {result.output_path} "
            f"({result.tables_count} tablas, {result.columns_count} columnas, "
            f"{result.relationships_count} relaciones, {result.file_size:,} bytes{origen})"
        )

        # Los riesgos de seguridad van al final, en un recuadro, para que sea lo último
        # que se lee (N15)
        if result.security_warnings:
            self.console.security(result.security_warnings)
        return True

    def _categorize_warnings(self, warnings: list[Any]) -> str:
        """
        Categoriza los warnings y genera un resumen.

        Args:
            warnings: Lista de ValidationIssue warnings

        Returns:
            str: Mensaje de resumen categorizado
        """
        categories = {
            "sin_pk": 0,
            "mysql_btree": 0,
            "mysql_primary": 0,
            "pg_camelcase": 0,
            "pg_tipos_espacios": 0,
            "mssql_autoreference": 0,
            "sin_tablas": 0,
            "sin_columnas": 0,
        }

        for warning in warnings:
            msg = warning.message.lower()
            if "no tiene primary key" in msg:
                categories["sin_pk"] += 1
            elif "btree sin columnas" in msg:
                categories["mysql_btree"] += 1
            elif "primary sin columnas" in msg:
                categories["mysql_primary"] += 1
            elif "camelcase" in msg:
                categories["pg_camelcase"] += 1
            elif "tipo con espacios" in msg:
                categories["pg_tipos_espacios"] += 1
            elif "autoreference" in msg or "auto-referencia" in msg:
                categories["mssql_autoreference"] += 1
            elif "no se encontraron tablas" in msg:
                categories["sin_tablas"] += 1
            elif "no tiene columnas" in msg:
                categories["sin_columnas"] += 1

        # Construir resumen
        parts = []
        if categories["sin_pk"] > 0:
            parts.append(_plural(categories["sin_pk"], "tabla sin PK", "tablas sin PK"))
        if categories["mysql_btree"] > 0:
            parts.append(_plural(categories["mysql_btree"], "índice BTREE sin columnas", "índices BTREE sin columnas"))
        if categories["mysql_primary"] > 0:
            parts.append(_plural(categories["mysql_primary"], "índice PRIMARY sin columnas", "índices PRIMARY sin columnas"))
        if categories["pg_camelcase"] > 0:
            parts.append(_plural(categories["pg_camelcase"], "identificador CamelCase", "identificadores CamelCase"))
        if categories["pg_tipos_espacios"] > 0:
            parts.append(_plural(categories["pg_tipos_espacios"], "tipo con espacios", "tipos con espacios"))
        if categories["mssql_autoreference"] > 0:
            parts.append(_plural(categories["mssql_autoreference"], "autorreferencia", "autorreferencias"))
        if categories["sin_tablas"] > 0:
            parts.append("esquema vacío")
        if categories["sin_columnas"] > 0:
            parts.append(_plural(categories["sin_columnas"], "tabla sin columnas", "tablas sin columnas"))

        total = _plural(len(warnings), "advertencia encontrada", "advertencias encontradas")
        if not parts:
            return total

        return f"{total} ({', '.join(parts)})"

    def validate_command(self, args: argparse.Namespace) -> bool:
        """Comando para validar archivos DBML usando caso de uso."""
        try:
            input_path: Path = validate_file_exists(args.input, "Archivo DBML")

            from scavengr.application import ValidateDBML, ValidationResult

            use_case: ValidateDBML = ValidateDBML()
            result: ValidationResult = use_case.execute(str(input_path))
        except Exception as e:
            return self._fail(str(e))

        if not result.is_valid:
            for error in result.get_errors():
                message = error.message
                if error.line:
                    message = f"Línea {error.line}: {message}"
                self.console.error(message)
            errores = _plural(len(result.get_errors()), "error", "errores")
            self.console.error(f"DBML inválido: {input_path} ({errores})")
            return False

        for warning in result.get_warnings():
            self.console.warning(warning.message)

        self.console.success(
            f"DBML válido: {input_path} "
            f"({result.tables_count} tablas, {result.relationships_count} relaciones)"
        )
        if result.has_warnings():
            self.console.info(self._categorize_warnings(result.get_warnings()))
        return True

    def dictionary_command(self, args: argparse.Namespace) -> bool:
        """Comando para generar diccionarios de datos usando caso de uso."""
        try:
            input_path: Path = validate_input_file_format(args.input)
            try:
                validate_write_permissions(args.output)
            except Exception as e:
                return self._fail(f"No se puede escribir en {args.output}: {e}")

            output_format: str = validate_output_format(args.output, args.format)
            logger.debug(f"Formato de salida: {output_format}")

            # Configuración solo para el contexto del diccionario (nombre del sistema)
            from scavengr.config.env_config import EnvConfigManager

            env_manager: EnvConfigManager = EnvConfigManager(
                getattr(args, "env_file", None)
            )
            generation_config: Dict[str, Any] = env_manager.get_generation_config()

            from scavengr.application import DictionaryResult, GenerateDictionary

            use_case: GenerateDictionary = GenerateDictionary(config=generation_config)
            result: DictionaryResult = use_case.execute(
                input_path=str(input_path),
                output_path=args.output,
                output_format=output_format,
            )
        except Exception as e:
            return self._fail(str(e))

        if not result.success:
            return self._fail(f"No se pudo generar el diccionario: {result.error_message}")

        # Campos que no se pudieron calcular: el diccionario sale, pero no en silencio (N16)
        for warning in result.warnings:
            self.console.warning(warning)

        self.console.success(
            f"Diccionario generado: {result.output_path} "
            f"({result.entries_count} entradas, {result.format.upper()}, "
            f"{result.file_size:,} bytes)"
        )
        return True

    def report_command(self, args: argparse.Namespace) -> bool:
        """Comando para generar informes avanzados usando caso de uso."""
        try:
            input_path: Path = validate_file_exists(args.input, "Archivo DBML")

            from scavengr.application import GenerateReport, ReportResult

            use_case: GenerateReport = GenerateReport(version=self.version)
            result: ReportResult = use_case.execute(str(input_path), args.output)
        except Exception as e:
            return self._fail(str(e))

        if not result.success:
            return self._fail(result.error_message or "No se pudo generar el informe")

        self.console.success(
            f"Informe generado: {result.output_path} "
            f"({result.format.upper()}, {result.tables_analyzed} tablas, "
            f"{result.columns_analyzed} columnas, calidad {result.quality_score}%)"
        )
        return True

    def cache_command(self, args: argparse.Namespace) -> bool:
        """Comando para ver y vaciar la caché de metadatos."""
        from scavengr.infrastructure.cache import MetadataCache

        try:
            cache = MetadataCache()
            entries = cache.list_entries()
            legacy = _legacy_cache()
            legacy_entries = legacy.list_entries() if legacy else []
        except Exception as e:
            return self._fail(f"No se pudo leer la caché: {e}")

        if args.cache_action == "info":
            self.console.info(f"Caché: {cache.cache_dir}")
            if not entries:
                self.console.info("La caché está vacía.")
            else:
                total = sum(entry["size_bytes"] for entry in entries)
                self.console.info(
                    f"{_plural(len(entries), 'entrada', 'entradas')}, {_size(total)}"
                )
                for entry in entries:
                    self.console.info(f"  {_describe_entry(entry)}")
            if legacy_entries:
                self.console.info(
                    f"Hay {_plural(len(legacy_entries), 'archivo', 'archivos')} de una "
                    f"caché anterior en {legacy.cache_dir if legacy else ''} (de una "
                    "versión que la guardaba en el directorio de trabajo). "
                    "'scavengr cache clear' también los borra."
                )
            return True

        # clear
        if args.expired:
            deleted = cache.clear(expired_only=True)
            self.console.success(
                f"Se borraron {_plural(deleted, 'entrada vencida', 'entradas vencidas')} "
                "de la caché."
            )
            return True

        count = len(entries) + len(legacy_entries)
        if not count:
            self.console.info("La caché está vacía; no hay nada que borrar.")
            return True
        if not args.yes:
            size = sum(e["size_bytes"] for e in entries + legacy_entries)
            try:
                response = input(
                    f"¿Borrar {_plural(count, 'entrada', 'entradas')} ({_size(size)}) "
                    "de la caché? (y/N): "
                )
            except EOFError:
                response = ""
            if response.strip().lower() not in ("y", "yes", "s", "sí", "si"):
                self.console.info("No se borró nada.")
                return True
        deleted = cache.clear() + (legacy.clear() if legacy else 0)
        if legacy:
            _remove_if_empty(legacy.cache_dir)
        self.console.success(
            f"Se borraron {_plural(deleted, 'entrada', 'entradas')} de la caché."
        )
        return True

    def init_command(self, args: argparse.Namespace) -> bool:
        """Comando para inicializar configuración de Scavengr."""
        try:
            # Determinar ruta del archivo .env
            if args.global_config:
                env_path: str = os.path.expanduser("~/.scavengr.env")
                config_type: str = "global"
            else:
                env_path = os.path.join(os.getcwd(), ".env")
                config_type = "local"

            # Verificar si ya existe
            if os.path.exists(env_path):
                response: str = input(
                    f"Ya existe una configuración {config_type} en {env_path}. ¿Sobrescribir? (y/N): "
                )
                if response.lower() not in ["y", "yes", "sí", "s"]:
                    self.console.info("Inicialización cancelada; el archivo no cambió.")
                    return True

            # Contenido del archivo .env de ejemplo
            env_content: str = """
# ====================================================================
# SCAVENGR - CONFIGURACIÓN DE VARIABLES DE ENTORNO
# ====================================================================

# CONFIGURACIÓN DE BASE DE DATOS (REQUERIDA)
DB_TYPE=postgresql
DB_HOST=localhost
DB_PORT=5432
DB_NAME=mi_base_datos
DB_USER=usuario_bd
DB_PASSWORD=contraseña_segura

# CONFIGURACIÓN DEL SISTEMA (OPCIONAL)
SOURCE_SYSTEM_NAME=Mi Sistema
SOURCE_SYSTEM_VERSION=1.0
SOURCE_ENVIRONMENT=production
OUTPUT_FILE_PREFIX=diccionario_datos

# ====================================================================
# INSTRUCCIONES:
# 1. Edite las variables DB_* con sus credenciales reales
# 2. Mantenga este archivo seguro (no lo comparta)
# 3. Para más información: https://github.com/JasRockr/Scavengr#configuración
# ====================================================================
"""

            # Crear directorio si no existe
            os.makedirs(os.path.dirname(env_path), exist_ok=True)

            # Escribir archivo
            with open(env_path, "w", encoding="utf-8") as f:
                f.write(env_content)
        except Exception as e:
            return self._fail(f"No se pudo crear la configuración: {e}")

        self.console.success(f"Configuración {config_type} creada: {env_path}")
        self.console.info("")
        self.console.info("Próximos pasos:")
        if config_type == "global":
            self.console.info(f"   1. Edite el archivo: {env_path}")
        else:
            self.console.info("   1. Edite el archivo .env en este directorio")
        self.console.info("   2. Configure sus credenciales de base de datos")
        self.console.info("   3. Ejecute: scavengr extract -o mi-esquema.dbml")
        return True


def setup_argument_parser() -> argparse.ArgumentParser:
    """
    Configura y retorna el parser de argumentos CLI.

    Returns:
        ArgumentParser configurado con todos los comandos y opciones.
    """
    cli: ScavengrCLI = ScavengrCLI()

    # Parser principal con ejemplos
    examples: str = """
EJEMPLOS DE USO:

  Flujo completo (orden recomendado):
    scavengr init                                  # Configuración inicial (una sola vez)
    scavengr extract -o mi-esquema.dbml            # Extraer metadatos de la BD
    scavengr validate -i mi-esquema.dbml           # Validar estructura DBML
    scavengr dictionary -i mi-esquema.dbml -o dict.xlsx  # Generar diccionario
    scavengr report -i mi-esquema.dbml -o report.json    # Análisis detallado

  Comandos individuales:
    scavengr init --global                         # Config global en home directory
    scavengr validate -i esquema.dbml              # Solo validar (sin cambios)
    scavengr dictionary -i esquema.dbml -o dict.csv     # Exportar a CSV
    scavengr report -i esquema.dbml -o report.json      # Solo reporte

  Uso con caché (24 horas):
    scavengr extract --cache -o schema.dbml        # Primera extracción (crea caché)
    scavengr extract --cache -o schema.dbml        # Siguientes: lee de la caché
    scavengr extract --cache --force-refresh -o schema.dbml  # Invalidar y reextraer

  Modo detallado (debugging):
    scavengr --verbose extract -o schema.dbml      # Ver detalles de la extracción
    scavengr --verbose validate -i schema.dbml     # Ver detalles de validación

PARA MÁS INFORMACIÓN:
  scavengr <comando> --help    # Ayuda específica de cada comando
  GitHub: https://github.com/JasRockr/Scavengr
  Email: jsonrivera@proton.me
"""

    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="scavengr",
        description="Scavengr - Descubre lo que tus bases esconden",
        epilog=examples,
        formatter_class=ScavengrHelpFormatter,
    )

    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"Scavengr {cli.version}",
        help="Muestra la versión actual de Scavengr y sale.",
    )

    # Agregar argumento verbose
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Muestra el detalle de cada paso, con fecha, nivel y módulo.",
    )

    # Subcommands
    subparsers: Any = parser.add_subparsers(dest="command", help="Comandos disponibles")

    # Comando extract
    extract_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.EXTRACT,
        help="Extraer metadatos de base de datos y generar DBML",
        description="Extrae metadatos completos de la BD configurada en .env",
        epilog="""
EJEMPLOS:
  scavengr extract -o mi-bd.dbml                  # Salida en archivo especificado
  scavengr extract                                # Usa nombre por defecto (prefijo_extracted.dbml)
  scavengr --verbose extract -o schema.dbml       # Con información de debugging
  scavengr extract --env-file .env.production     # Usar archivo .env alternativo

  Uso con caché (recomendado para esquemas grandes):
  scavengr extract --cache -o schema.dbml         # Habilitar caché (primera vez)
  scavengr extract --cache -o schema.dbml         # Leer de la caché
  scavengr extract --cache --force-refresh -o schema.dbml  # Invalidar caché

SISTEMA DE CACHÉ:
  Características:
    • Formato: JSON (solo la estructura de la base; nunca filas ni contraseñas)
    • Vence a las 24 horas; lo vencido se borra solo al guardar otra entrada
    • Ubicación: la carpeta de caché del usuario (scavengr cache info la muestra)
    • Una entrada por tipo + host + puerto + base + usuario

  Flags:
    --cache              Habilita caché de metadatos
    --force-refresh      Invalida caché existente (requiere --cache)

  Primer uso:
    1. scavengr extract --cache -o schema.dbml  # Extrae y guarda en caché
    2. scavengr extract --cache -o schema.dbml  # Lee desde caché (rápido)
    3. Si BD cambia: --force-refresh para actualizar

SALIDA:
  - Archivo DBML con tablas, columnas, relaciones e índices
  - Resumen con el conteo de tablas, columnas y relaciones, y si salió de la caché
  - Con --verbose, el detalle de cada paso
        """,
        formatter_class=ScavengrHelpFormatter,
    )
    extract_parser.add_argument(
        "-o",
        "--output",
        help="Archivo DBML de salida (por defecto: <prefijo>_extracted.dbml)",
    )
    extract_parser.add_argument(
        "--env-file",
        help="Archivo .env a usar. Con esta opción no se leen .env.local, .env ni ~/.scavengr.env; las variables del proceso completan lo que el archivo no defina",
    )
    extract_parser.add_argument(
        "--cache",
        action="store_true",
        help="Guarda los metadatos en la caché del usuario y los reutiliza durante 24 horas (ver 'scavengr cache')",
    )
    extract_parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="Invalida caché existente y reextrae desde BD (requiere --cache, útil cuando el esquema ha cambiado)",
    )

    # Comando validate
    validate_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.VALIDATE,
        help="Validar archivo DBML existente",
        description="Revisa estructura y relaciones de un archivo DBML",
        epilog="""
EJEMPLOS:
  scavengr validate -i mi-esquema.dbml            # Validar
  scavengr --verbose validate -i esquema.dbml     # Con detalles de cada validación

VALIDACIONES REALIZADAS:
  - Existencia y permisos del archivo
  - Que el archivo se pueda parsear
  - Tablas con columnas y llave primaria
  - Relaciones que apuntan a tablas y columnas existentes
  - Patrones por motor (índices sin columnas, camelCase, tipos con espacios)

  No es una validación completa del formato DBML.

SALIDA:
  - Errores y advertencias
  - Estadísticas: tablas y relaciones
        """,
        formatter_class=ScavengrHelpFormatter,
    )
    validate_parser.add_argument(
        "-i", "--input", required=True, help="Ruta al archivo DBML a validar"
    )

    # Comando dictionary
    dict_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.DICTIONARY,
        help="Generar diccionario de datos desde DBML",
        description="Genera el diccionario de datos: una fila por columna con 19 campos",
        epilog="""
EJEMPLOS:
  scavengr dictionary -i esquema.dbml -o diccionario.xlsx   # Excel
  scavengr dictionary -i esquema.dbml -o diccionario.csv    # CSV
  scavengr dictionary -i esquema.dbml -o diccionario.json   # JSON

CAMPOS GENERADOS (19):
  TABLA, NOMBRE_DATO, TIPO_DE_DATO, LONGITUD, DESCRIPCION, REGEX,
  MASCARA, CRITERIOS_CALIDAD, TABLA_MAESTRA, CAMPO_MAESTRO,
  TIPO_RELACION, ES_MAESTRA, ES_PK, ES_NULLABLE, EJEMPLOS_VALIDOS,
  FUENTE_CAPTURA, MODULO, SENSIBILIDAD, OBSERVACIONES

FORMATOS SOPORTADOS:
  .xlsx - Excel con formato y colores
  .csv  - CSV separado por comas, en UTF-8 con BOM para que Excel lea los acentos
  .json - JSON en UTF-8
  Con -f se fija el formato sin importar la extensión.
        """,
        formatter_class=ScavengrHelpFormatter,
    )
    dict_parser.add_argument(
        "-i", "--input", required=True, help="Ruta al archivo DBML de entrada"
    )
    dict_parser.add_argument(
        "-o", "--output", required=True, help="Ruta del archivo de salida"
    )
    dict_parser.add_argument(
        "-f",
        "--format",
        choices=Formats.SUPPORTED,
        help="Formato de salida (se detecta automáticamente por extensión)",
    )

    # Comando report
    report_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.REPORT,
        help="Generar informe con análisis desde archivo DBML",
        description="Genera un informe de calidad del esquema",
        epilog="""
EJEMPLOS:
  scavengr report -i esquema.dbml -o reporte.xlsx      # Reporte Excel
  scavengr report -i esquema.dbml -o reporte.json      # Reporte JSON
  scavengr --verbose report -i esquema.dbml -o reporte.xlsx  # Con detalles

ANÁLISIS INCLUIDO:
  Score de calidad (4 dimensiones):
    - Completitud
    - Integridad referencial
    - Consistencia de nombres
    - Documentación

  Estadísticas:
    - Distribución de tipos de datos
    - Relaciones
    - Sensibilidad de las columnas

  Recomendaciones

SALIDA:
  - .xlsx: Excel de 5 hojas (Resumen General, Calidad de Datos,
    Tipos de Datos, Seguridad, Recomendaciones)
  - .json: JSON
  Con otra extensión, el comando falla sin escribir nada.
        """,
        formatter_class=ScavengrHelpFormatter,
    )
    report_parser.add_argument(
        "-i", "--input", required=True, help="Ruta al archivo DBML de entrada"
    )
    report_parser.add_argument(
        "-o", "--output", required=True, help="Archivo de informe: .xlsx o .json"
    )

    # Comando init (nuevo)
    cache_parser: argparse.ArgumentParser = subparsers.add_parser(
        "cache",
        help="Ver o vaciar la caché de metadatos de extract --cache",
        description="Muestra o borra la caché de metadatos que crea 'extract --cache'",
        epilog="""
EJEMPLOS:
  scavengr cache info                 # Dónde está, cuánto ocupa y qué contiene
  scavengr cache clear                # Borra todo (pide confirmación)
  scavengr cache clear --yes          # Borra todo sin preguntar (para scripts)
  scavengr cache clear --expired      # Borra solo lo vencido (no pregunta)

UBICACIÓN:
  Windows: %LOCALAPPDATA%\\Scavengr\\Cache
  Linux:   ~/.cache/scavengr (o $XDG_CACHE_HOME/scavengr)
  macOS:   ~/Library/Caches/Scavengr
  SCAVENGR_CACHE_DIR la cambia.

  La caché guarda solo la estructura de la base (tablas, columnas, restricciones,
  índices), nunca valores de las filas ni contraseñas. Las entradas vencen a las
  24 horas y se borran solas al guardar otra.
        """,
        formatter_class=ScavengrHelpFormatter,
    )
    cache_actions: Any = cache_parser.add_subparsers(
        dest="cache_action", required=True, metavar="{info,clear}"
    )
    cache_actions.add_parser("info", help="Muestra dónde está la caché y qué contiene")
    clear_parser = cache_actions.add_parser("clear", help="Borra la caché")
    clear_parser.add_argument(
        "--expired", action="store_true", help="Borra solo las entradas vencidas"
    )
    clear_parser.add_argument(
        "-y", "--yes", action="store_true", help="No pide confirmación"
    )

    init_parser: argparse.ArgumentParser = subparsers.add_parser(
        "init",
        help="Inicializar configuración de Scavengr (crear .env)",
        description="Crea archivo .env con plantilla de configuración",
        epilog="""
EJEMPLOS:
  scavengr init                     # Crear .env en directorio actual
  scavengr init --global            # Crear ~/.scavengr.env global

CONFIGURACIÓN:
  El archivo .env contiene:
    - Tipo y credenciales de BD (PostgreSQL, MySQL, SQL Server)
    - Parámetros de generación (prefijos, nombres de sistema)

NOTAS:
  - Si el archivo ya existe, pregunta antes de sobrescribirlo
  - Los valores por defecto son ejemplos (ACTUALIZAR con tus datos)
  - Precedencia: variables del proceso > .env.local > .env > ~/.scavengr.env

SEGURIDAD:
  - El archivo .env contiene credenciales: nunca lo incluyas en commits de Git
  - La plantilla trae valores de ejemplo, sin credenciales reales
  - Se recomienda chmod 600 ~/.scavengr.env (lectura y escritura solo para tu usuario)
        """,
        formatter_class=ScavengrHelpFormatter,
    )
    init_parser.add_argument(
        "--global",
        action="store_true",
        dest="global_config",
        help="Crear configuración global en directorio home",
    )

    return parser


def execute_command(
    command: str, args: argparse.Namespace, console: Optional[Console] = None
) -> bool:
    """
    Dispatcher de comandos - ejecuta el comando correspondiente.

    Args:
        command: Nombre del comando a ejecutar
        args: Argumentos parseados
        console: Salida a usar (por defecto, sin color)

    Returns:
        bool: True si el comando se ejecutó exitosamente

    Raises:
        ProcessingError: Si hay error en el procesamiento
    """
    cli: ScavengrCLI = ScavengrCLI(console)

    command_map: Dict[str, Any] = {
        Commands.EXTRACT: cli.extract_command,
        Commands.VALIDATE: cli.validate_command,
        Commands.DICTIONARY: cli.dictionary_command,
        Commands.REPORT: cli.report_command,
        "init": cli.init_command,
        "cache": cli.cache_command,
    }

    command_func: Optional[Callable[[argparse.Namespace], bool]] = command_map.get(
        command
    )
    if not command_func:
        raise ProcessingError("comando", f"Comando desconocido: {command}")

    result: bool = command_func(args)
    return result


def main(argv: Optional[List[str]] = None) -> int:
    """Punto de entrada de la CLI.

    Args:
        argv: Argumentos (sin el nombre del programa). Por defecto, los de ``sys.argv``.

    Returns:
        int: Código de salida (0 = éxito, 1 = error).
    """
    _ensure_encodable_streams()
    parser: argparse.ArgumentParser = setup_argument_parser()
    args: argparse.Namespace = parser.parse_args(argv)

    console = Console(
        color_out=supports_color(sys.stdout), color_err=supports_color(sys.stderr)
    )
    _configure_logging(args.verbose, console)
    logger.debug(f"Argumentos: {vars(args)}")

    if not args.command:
        parser.print_help()
        return 1

    try:
        success: bool = execute_command(args.command, args, console)
        return 0 if success else 1
    except KeyboardInterrupt:
        console.error("Operación cancelada por el usuario")
        return 1
    except Exception as e:
        console.error(str(e))
        logger.debug("Detalle del error", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
