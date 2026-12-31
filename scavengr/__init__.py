"""Scavengr - Descubre lo que tus bases esconden.

Scavengr es una herramienta ligera y multiplataforma para explorar, procesar
y documentar metadatos de bases de datos. Convierte estructuras de esquemas
en DBML validado, genera diccionarios de datos en múltiples formatos y
revela insights ocultos que antes quedaban bajo tierra.

Porque en cada tabla, cada columna y cada índice... cada dato cuenta su historia.

Como librería, la entrada es la fachada::

    import scavengr as sg

    catalogo = sg.scan(env_file="lector.env")
    sg.export(catalogo, "esquema.dbml")
    sg.dictionary(catalogo, "diccionario.xlsx")

Architecture:
    - core/: Entidades de dominio e interfaces (Clean Architecture)
    - application/: Casos de uso y lógica de aplicación
    - infrastructure/: Implementaciones de infraestructura (database, parsers,
      formatters, exporters)
    - config/: Configuración y gestión de entorno
    - utils/: Utilidades transversales (logging, validación, excepciones)

Author: Json Rivera
"""

import logging
import sys
import warnings
from typing import TYPE_CHECKING, Any

# Librería: sin handler propio, quien la use decide a dónde van los logs
logging.getLogger(__name__).addHandler(logging.NullHandler())

# Intentar importar la versión desde un archivo separado
try:
    from scavengr._version import __version__ as __version__
except ImportError:
    # Copia sin instalar (sin el _version.py que genera setuptools-scm): no se inventa
    __version__ = "unknown"

# Metadatos del paquete
__author__ = "Json Rivera"
__email__ = "jsonrivera@proton.me"
__description__ = "Descubre lo que tus bases esconden."
__project_name__ = "Scavengr"

# Validación de compatibilidad de Python
# Para quien ejecuta el código sin instalarlo: pip ya exige requires-python
if sys.version_info < (3, 11):  # noqa: UP036
    raise RuntimeError("Scavengr requiere Python 3.11 o superior")

# La fachada: import scavengr as sg (PR 1f). api.py carga lo pesado al llamar. Va
# después de la comprobación de la versión: en un Python viejo ni siquiera se importa
from scavengr.api import dictionary, export, load, report, scan  # noqa: E402
from scavengr.utils.exceptions import (  # noqa: E402
    ConfigError,
    ConnectionFailed,
    FileNotFoundError,
    InputTooLarge,
    InvalidCatalog,
    InvalidDBML,
    InvalidFormatError,
    InvalidRules,
    MissingDependency,
    NotWritable,
    ProcessingError,
    ScavengrError,
    ScavengrSecurityWarning,
    UnsupportedSource,
)

if TYPE_CHECKING:
    from scavengr.application.dictionary import DictionaryResult
    from scavengr.application.export import ExportResult
    from scavengr.application.report import ReportResult
    from scavengr.catalog import Catalog, CatalogWarning
    from scavengr.sampling import SampleOptions

__all__ = [
    "__version__",
    # Fachada
    "scan",
    "load",
    "export",
    "dictionary",
    "report",
    # Tipos de lo que devuelven
    "Catalog",
    "CatalogWarning",
    "SampleOptions",
    "ExportResult",
    "DictionaryResult",
    "ReportResult",
    # Errores y avisos
    "ScavengrError",
    "ScavengrSecurityWarning",
    "ConfigError",
    "ConnectionFailed",
    "FileNotFoundError",
    "InputTooLarge",
    "InvalidCatalog",
    "InvalidDBML",
    "InvalidFormatError",
    "InvalidRules",
    "MissingDependency",
    "NotWritable",
    "ProcessingError",
    "UnsupportedSource",
]

# Tipos públicos: se cargan al pedirlos (pydantic y compañía no van en el import)
_LAZY = {
    "Catalog": "scavengr.catalog",
    "CatalogWarning": "scavengr.catalog",
    "ExportResult": "scavengr.application.export",
    "DictionaryResult": "scavengr.application.dictionary",
    "ReportResult": "scavengr.application.report",
    "SampleOptions": "scavengr.sampling",
}

# Los nombres de primer nivel de la 0.0.5: siguen con aviso en 0.5.x y se quitan en la
# 0.6 (decisión del autor, 27 dic 2026)
_DEPRECATED = {
    "DBMLParser": ("scavengr.infrastructure.parsers", "scavengr.load"),
    "DBMLFormatter": ("scavengr.infrastructure.formatters", "scavengr.export"),
    "OutputWriter": ("scavengr.infrastructure.exporters", "scavengr.dictionary"),
    "DatabaseConnector": ("scavengr.infrastructure.database", "scavengr.scan"),
    "MetadataScanner": ("scavengr.infrastructure.database", "scavengr.scan"),
    "EnvConfigManager": ("scavengr.config.env_config", "scavengr.scan(env_file=...)"),
    "Column": ("scavengr.core.entities", "scavengr.Catalog"),
    "Table": ("scavengr.core.entities", "scavengr.Catalog"),
    "Relationship": ("scavengr.core.entities", "scavengr.Catalog"),
    "Index": ("scavengr.core.entities", "scavengr.Catalog"),
    "DatabaseSchema": ("scavengr.core.entities", "scavengr.Catalog"),
}


# Fuera de la vista de mypy: con __getattr__ visible, cualquier atributo de scavengr
# sería Any. Los tipos públicos están declarados arriba (TYPE_CHECKING); los nombres de
# la 0.0.5 existen solo en ejecución, con su aviso (hallazgo de gate-reviewer)
if not TYPE_CHECKING:

    def __getattr__(name: str) -> Any:
        """Carga los tipos públicos al pedirlos y avisa de los nombres de la 0.0.5."""
        import importlib

        if name in _LAZY:
            return getattr(importlib.import_module(_LAZY[name]), name)
        if name in _DEPRECATED:
            module, replacement = _DEPRECATED[name]
            warnings.warn(
                f"scavengr.{name} está obsoleto en el primer nivel del paquete y se "
                f"quita en la 0.6: usa {replacement}, o impórtalo de {module}.{name}.",
                DeprecationWarning,
                stacklevel=2,
            )
            return getattr(importlib.import_module(module), name)
        raise AttributeError(f"module 'scavengr' has no attribute {name!r}")

    def __dir__() -> list[str]:
        return sorted(set(globals()) | set(__all__))


def main() -> int:
    """Entry point para el CLI de Scavengr.

    Redirige la ejecución al módulo cli.py que contiene la implementación
    completa del CLI.

    Returns:
        int: Código de salida del CLI (0 = éxito, != 0 = error)
    """
    from scavengr.cli import main as cli_main

    return cli_main()
