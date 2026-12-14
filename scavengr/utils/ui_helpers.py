"""scavengr.utils.ui_helpers
==============================

Helpers para interfaz de usuario y feedback visual en consola.
Provee funciones para mostrar mensajes coloreados y formateados.

Author: Json Rivera
"""

import sys
import warnings

__all__ = ["provide_user_feedback"]


def provide_user_feedback(message: str, level: str = "info") -> None:
    """Proporciona feedback mejorado al usuario con colores y formateo.

    Args:
        message: Mensaje a mostrar.
        level: Nivel del mensaje (info, warning, error, success).

    Examples:
        >>> provide_user_feedback("Operacion exitosa", "success")  # doctest: +SKIP
        >>> provide_user_feedback("Advertencia detectada", "warning")  # doctest: +SKIP
        >>> provide_user_feedback("Error critico", "error")  # doctest: +SKIP

    Deprecated:
        Desde la 0.0.5. La librería no escribe en la consola; esta función se quitará
        tras dos versiones menores.

    Note:
        Los colores ANSI pueden no funcionar en todas las consolas.
        En Windows cmd/PowerShell antiguo puede verse sin colores.
    """
    colors = {
        "info": "\033[94m",  # Azul
        "warning": "\033[93m",  # Amarillo
        "error": "\033[91m",  # Rojo
        "success": "\033[92m",  # Verde
        "reset": "\033[0m",  # Reset
    }

    # Prefijos sin emojis para compatibilidad multiplataforma
    prefixes = {
        "info": "[INFO]",
        "warning": "[WARNING]",
        "error": "[ERROR]",
        "success": "[SUCCESS]",
    }

    warnings.warn(
        "provide_user_feedback está obsoleta: la librería no escribe en la consola. "
        "Usa logging o la salida de tu propia aplicación.",
        DeprecationWarning,
        stacklevel=2,
    )
    color = colors.get(level, colors["info"])
    prefix = prefixes.get(level, "[INFO]")

    message_formatted = f"{color}{prefix} {message}{colors['reset']}"

    # Usar sys.stdout con manejo explícito de encoding para Windows
    try:
        print(message_formatted, flush=True)
    except UnicodeEncodeError:
        # Fallback: reemplazar caracteres problemáticos
        safe_message = message_formatted.encode(
            sys.stdout.encoding or "utf-8", errors="replace"
        ).decode(sys.stdout.encoding or "utf-8")
        print(safe_message, flush=True)
