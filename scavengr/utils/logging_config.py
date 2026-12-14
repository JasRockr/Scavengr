"""scavengr.utils.logging_config
=================================

Utilidades de logging para quien usa Scavengr como librería: un formateador con
color ANSI y `setup_logging`, que configura solo el logger del paquete. La
librería no las llama por su cuenta; la salida de la CLI vive en `scavengr.cli`.

Author: Json Rivera
Date: 2025-10-09
Version: 0.0.3
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any, Optional

__all__ = ["setup_logging", "ColorFormatter", "supports_color", "DEFAULT_LOG_FORMAT"]


# Constantes de configuración
DEFAULT_LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


class ColorFormatter(logging.Formatter):
    """Formateador con colores ANSI configurables por nivel.

    Args:
        fmt: Formato del mensaje (opcional).
        datefmt: Formato de fecha (opcional).
        use_color: Si True aplica colores cuando el stream lo soporte.
    """

    COLORS = {
        "DEBUG": "\033[36m",  # Cyan
        "INFO": "\033[32m",  # Green
        "WARNING": "\033[33m",  # Yellow
        "ERROR": "\033[31m",  # Red
        "CRITICAL": "\033[1;41m",  # Bold White on Red background
    }
    RESET = "\033[0m"

    def __init__(
        self,
        fmt: Optional[str] = None,
        datefmt: Optional[str] = None,
        use_color: bool = True,
    ):
        super().__init__(fmt=fmt, datefmt=datefmt)
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        if self.use_color and record.levelname in self.COLORS:
            color = self.COLORS[record.levelname]
            message = f"{color}{message}{self.RESET}"
        return message


_TRUE = ("1", "true", "yes", "on")
_FALSE = ("0", "false", "no", "off")


def _enable_windows_vt(stream: Any) -> bool:
    """Activa las secuencias ANSI en la consola de Windows; False si no se puede."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = msvcrt.get_osfhandle(stream.fileno())
        mode = wintypes.DWORD()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        enable_vt = 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        if mode.value & enable_vt:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | enable_vt))
    except (AttributeError, OSError, ValueError, ImportError):
        return False


def supports_color(stream: Optional[Any] = None) -> bool:
    """Decide si conviene escribir colores ANSI en ``stream`` (``sys.stdout`` por defecto).

    En orden: ``NO_COLOR`` (cualquier valor no vacío) los apaga; ``SCAVENGR_FORCE_COLOR``
    los fuerza o los apaga (``1``/``0``); ``FORCE_COLOR`` no vacío los fuerza. Si no hay
    ninguna, solo hay color en una terminal interactiva; en Windows, además, si la
    consola acepta secuencias ANSI.
    """
    if os.getenv("NO_COLOR"):
        return False
    forced = (os.getenv("SCAVENGR_FORCE_COLOR") or "").strip().lower()
    if forced in _TRUE:
        return True
    if forced in _FALSE:
        return False
    if os.getenv("FORCE_COLOR"):
        return True

    stream = sys.stdout if stream is None else stream
    try:
        if not stream.isatty():
            return False
    except (AttributeError, ValueError):
        return False
    if sys.platform == "win32":
        return _enable_windows_vt(stream)
    return os.getenv("TERM") != "dumb"


def setup_logging(
    verbose: bool = False,
    name: str = "scavengr",
    log_file: Optional[str] = None,
    file_level: int = logging.INFO,
    force_color: Optional[bool] = None,
    fmt: Optional[str] = None,
) -> logging.Logger:
    """Configura un logger con salida a consola (``sys.stderr``) y, opcionalmente, a archivo.

    Solo toca el logger ``name`` (por defecto ``scavengr``, el padre de todos los del
    paquete): no cambia el logger raíz ni reemplaza ``sys.stdout``. Llamarla otra vez
    reemplaza los handlers que añadió antes.

    Args:
        verbose: Si True activa nivel DEBUG, si False usa INFO.
        name: Nombre del logger a configurar.
        log_file: Ruta opcional para escribir logs a archivo.
        file_level: Nivel para el handler de archivo (por defecto INFO).
        force_color: True fuerza colores, False los apaga y None decide `supports_color`.
        fmt: Formato del log. Si no se da usa DEFAULT_LOG_FORMAT.

    Returns:
        El logger configurado.

    Examples:
        >>> logger = setup_logging(verbose=True)
        >>> logger.debug("Depuración detallada")
    """
    level: int = logging.DEBUG if verbose else logging.INFO
    logger: logging.Logger = logging.getLogger(name)
    logger.setLevel(level)

    for old in [h for h in logger.handlers if getattr(h, "_scavengr_setup", False)]:
        logger.removeHandler(old)
        old.close()

    use_color: bool = (
        force_color if force_color is not None else supports_color(sys.stderr)
    )
    log_format: str = fmt if fmt is not None else DEFAULT_LOG_FORMAT

    console_handler: logging.Handler = logging.StreamHandler(sys.stderr)
    console_handler.setFormatter(ColorFormatter(fmt=log_format, use_color=use_color))
    console_handler.setLevel(level)
    handlers = [console_handler]

    if log_file:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter(log_format))
        file_handler.setLevel(file_level)
        handlers.append(file_handler)

    for handler in handlers:
        setattr(
            handler, "_scavengr_setup", True
        )  # marca para reemplazarlo en otra llamada
        logger.addHandler(handler)
    return logger
