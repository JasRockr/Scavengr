"""scavengr.utils.exceptions
==============================

Excepciones personalizadas para Scavengr.
Todas las excepciones del proyecto heredan de ScavengrError. Las que reemplazan a una
excepción de Python (``ValueError``, ``ImportError``, ``PermissionError``,
``FileNotFoundError``) heredan también de ella: quien la capturaba no nota el cambio.

Author: Json Rivera
"""

import builtins

__all__ = [
    "ScavengrError",
    "UnsupportedSource",
    "InvalidCatalog",
    "InvalidDBML",
    "InvalidRules",
    "InputTooLarge",
    "InvalidSchema",
    "MissingDependency",
    "NotWritable",
    "ConfigError",
    "ConnectionFailed",
    "FileNotFoundError",
    "InvalidFormatError",
    "ProcessingError",
    "ValidationError",
    "ScavengrSecurityWarning",
]


class ScavengrError(Exception):
    """Excepción base para todos los errores de Scavengr.

    Todas las excepciones personalizadas de Scavengr deben heredar de esta clase.
    """

    pass


class FileNotFoundError(ScavengrError, builtins.FileNotFoundError):
    """Excepción para archivos no encontrados.

    Args:
        filepath: Ruta del archivo que no se encontró.
        file_type: Tipo de archivo (para mensajes descriptivos).

    Examples:
        >>> raise FileNotFoundError("/path/to/file.dbml", "DBML")
        Traceback (most recent call last):
            ...
        scavengr.utils.exceptions.FileNotFoundError: DBML no encontrado:
            /path/to/file.dbml
    """

    def __init__(self, filepath: str, file_type: str = "archivo"):
        self.filepath = filepath
        self.file_type = file_type
        super().__init__(
            f"{file_type[:1].upper()}{file_type[1:]} no encontrado: {filepath}"
        )


class InvalidFormatError(ScavengrError, ValueError):
    """Excepción para formatos de archivo no válidos.

    Args:
        format_provided: Formato proporcionado que no es válido.
        valid_formats: Lista de formatos válidos.

    Examples:
        >>> raise InvalidFormatError(".txt", ["csv", "xlsx", "json"])
        Traceback (most recent call last):
            ...
        scavengr.utils.exceptions.InvalidFormatError: Formato no soportado: .txt.
            Formatos válidos: csv, xlsx, json
    """

    def __init__(self, format_provided: str, valid_formats: list[str]) -> None:
        self.format_provided = format_provided
        self.valid_formats = valid_formats
        super().__init__(
            f"Formato no soportado: {format_provided or '(sin extensión)'}. "
            f"Formatos válidos: {', '.join(valid_formats)}"
        )


class ProcessingError(ScavengrError):
    """Excepción para errores durante el procesamiento.

    Args:
        operation: Nombre de la operación que falló.
        details: Detalles del error.

    Examples:
        >>> raise ProcessingError("parseo DBML", "sintaxis invalida en linea 42")
        Traceback (most recent call last):
            ...
        scavengr.utils.exceptions.ProcessingError: Error procesando parseo DBML:
            sintaxis invalida en linea 42
    """

    def __init__(self, operation: str, details: str):
        self.operation = operation
        self.details = details
        super().__init__(f"Error procesando {operation}: {details}")


class ValidationError(ScavengrError):
    """Excepción para errores de validación de archivos y permisos.

    Recibe el mensaje descriptivo del error, igual que ``Exception``.

    Examples:
        >>> raise ValidationError("Sin permisos de escritura en /path/to/dir")
        Traceback (most recent call last):
            ...
        scavengr.utils.exceptions.ValidationError: Sin permisos de escritura en
            /path/to/dir
    """

    pass


class ConfigError(ScavengrError):
    """Excepción para configuración ausente o inválida (variables `DB_*`, archivo
    `.env`).

    Examples:
        >>> raise ConfigError("Variable requerida no configurada: DB_HOST")
        Traceback (most recent call last):
            ...
        scavengr.utils.exceptions.ConfigError: Variable requerida no configurada:
            DB_HOST
    """

    pass


class ConnectionFailed(ScavengrError):
    """Excepción para conexiones a la base de datos que no se pudieron abrir o no
    existen.

    El error original del driver queda en ``__cause__``.

    Examples:
        >>> raise ConnectionFailed(
        ...     "No se pudo conectar a PostgreSQL: connection refused"
        ... )
        Traceback (most recent call last):
            ...
        scavengr.utils.exceptions.ConnectionFailed: No se pudo conectar a PostgreSQL:
            connection refused
    """

    pass


class UnsupportedSource(ScavengrError, ValueError):
    """Motor de base de datos o conector que Scavengr no soporta.

    Examples:
        >>> raise UnsupportedSource("Tipo de base de datos no soportado: ORACLE")
        Traceback (most recent call last):
            ...
        scavengr.utils.exceptions.UnsupportedSource: Tipo de base de datos no soportado:
            ORACLE
    """


class InvalidCatalog(ScavengrError, ValueError):
    """Un catálogo que no es JSON o no cumple ``scavengr.catalog/v1``. El error de
    validación queda en ``__cause__``."""


class InvalidRules(ScavengrError, ValueError):
    """Un archivo de reglas que no es YAML seguro o no cumple ``scavengr.rules/v1``,
    o paquetes de reglas que no se pueden combinar. El mensaje dice el archivo y, si
    aplica, la línea y la columna; el error original queda en ``__cause__``."""


class InvalidDBML(ScavengrError, ValueError):
    """Archivo DBML vacío o que no se puede leer. El error original queda en
    ``__cause__``."""


class InputTooLarge(ScavengrError, ValueError):
    """Un archivo de entrada pesa más que el límite que Scavengr lee.

    Args:
        path: Ruta del archivo.
        label: Qué es, con su artículo (``"el DBML"``, ``"la entrada de la caché"``).
        limit: El límite, en bytes.
        hint: Cómo cambiar el límite, si se puede; va al final del mensaje.
    """

    def __init__(self, path: str, label: str, limit: int, hint: str = ""):
        self.path = path
        self.label = label
        self.limit = limit
        message = (
            f"{label[:1].upper()}{label[1:]} {path} pesa más de {_size(limit)}, el "
            "límite que Scavengr lee: no se abre para no agotar la memoria."
        )
        super().__init__(f"{message} {hint}" if hint else message)


def _size(size: int) -> str:
    """``1 MiB``, ``64 MiB``; menos de 1 MiB, en bytes."""
    mib = 1024 * 1024
    return f"{size // mib} MiB" if size >= mib and size % mib == 0 else f"{size} bytes"


class InvalidSchema(ScavengrError, ValueError):
    """Esquema del dominio incoherente (una FK con columnas desparejas) o ausente."""


class MissingDependency(ScavengrError, ImportError):
    """Falta un paquete opcional: el driver de un motor u openpyxl para Excel."""


class NotWritable(ScavengrError, PermissionError):
    """No se puede escribir en la carpeta de salida."""


class ScavengrSecurityWarning(UserWarning):
    """Un riesgo de la conexión que no impide escanear: un usuario que puede escribir
    en una base sin sesión de solo lectura (SQL Server) o un ``Engine`` que no abre la
    sesión en solo lectura.

    Se emite con :func:`warnings.warn`: Python la muestra por defecto, y quien la usa
    puede filtrarla o convertirla en error (``warnings.simplefilter("error",
    ScavengrSecurityWarning)``). El catálogo no la guarda, porque describe la
    conexión y no la base.
    """
