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
- scavengr info                               # versión, drivers y entorno

Author: Json Rivera
"""

import argparse
import codecs
import logging
import os
import platform
import re
import sys
import textwrap
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

# La versión del paquete (setuptools-scm), o "unknown" en una copia sin instalar
from scavengr import __version__

# Importar utilidades centralizadas
from scavengr.utils import (
    ColorFormatter,
    Commands,
    ConfigError,
    Formats,
    ProcessingError,
    ScavengrError,
    expand_path,
    input_limits,
    is_catalog_path,
    supports_color,
    validate_file_exists,
    validate_input_file_format,
    validate_output_format,
    validate_write_permissions,
)

logger = logging.getLogger(__name__)

# Lo que no se escribe tal cual en la terminal (N38): los caracteres de control menos
# el tabulador y el salto de línea (ESC abre secuencias que borran la pantalla, cambian
# el título o crean enlaces; el retorno reescribe la línea), DEL, los de control de 8
# bits (0x9b es otro CSI) y los que invierten la dirección del texto
_INVISIBLE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def _visible(text: str) -> str:
    """``text`` con los caracteres de :data:`_INVISIBLE` escritos como ``\\x1b`` o
    ``\\u202e``: un nombre de la base o del DBML no puede manejar la terminal."""

    def escape(match: re.Match[str]) -> str:
        code = ord(match.group())
        return f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}"

    return _INVISIBLE.sub(escape, text)


def _safe_text(text: str = "", style: str = "") -> Any:
    """Un ``rich.text.Text`` con ``text`` pasado por :func:`_visible`."""
    from rich.text import Text

    return Text(_visible(text), style=style)


# Con --verbose, los logs de la librería salen con fecha, nivel y módulo
VERBOSE_LOG_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


# ===================================================================
# FORMATTER PERSONALIZADO PARA HELP CON EJEMPLOS
# ===================================================================


class ScavengrHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Ayuda en texto plano, con los ejemplos tal cual (sin terminal interactiva)."""

    def add_usage(
        self, usage: Any, actions: Any, groups: Any, prefix: Any = None
    ) -> None:
        super().add_usage(usage, actions, groups, "Uso: " if prefix is None else prefix)


# Acento de la CLI en una terminal interactiva: el ámbar de la página de inicio
_ACENTO = "#F2A33A"
_TEMA = {
    "acento": f"bold {_ACENTO}",
    "exito": "bold green",
    "aviso": "yellow",
    "error": "bold red",
    "tenue": "dim",
}


# El nombre en ASCII art (pyfiglet, fuente "slant"), solo ASCII para cualquier consola
_BANNER = r"""
   _____
  / ___/_________ __   _____  ____  ____ ______
  \__ \/ ___/ __ `/ | / / _ \/ __ \/ __ `/ ___/
 ___/ / /__/ /_/ /| |/ /  __/ / / / /_/ / /
/____/\___/\__,_/ |___/\___/_/ /_/\__, /_/
                                 /____/
"""[1:]
_TAGLINE = "Descubre lo que tus bases esconden"
_DOCS_URL = "https://scavengr.jsonrivera.dev/docs/"
_LEGAL_URL = "https://scavengr.jsonrivera.dev/docs/legal/fuentes/"
_REPO_URL = "https://github.com/JasRockr/Scavengr"


def _interactive(stream: Any) -> bool:
    """True si ``stream`` es una terminal interactiva con color permitido.

    Solo entonces la CLI usa tablas, paneles y progreso con ``rich``. En un archivo, un
    pipe, CI o con ``NO_COLOR``, la salida es texto plano línea a línea.
    """
    try:
        tty = bool(stream.isatty())
    except (AttributeError, ValueError):
        return False
    # Una instalación incompleta (sin rich) usa la salida plana en vez de fallar
    return (
        tty
        and supports_color(stream)
        and not _missing_dependencies(["rich", "rich_argparse"])
    )


# Dependencias obligatorias: (módulo que se importa, paquete que lo instala)
_REQUIRED = [
    ("dotenv", "python-dotenv"),
    ("openpyxl", "openpyxl"),
    ("pydbml", "pydbml"),
    ("pyparsing", "pyparsing"),
    ("rich", "rich"),
    ("rich_argparse", "rich-argparse"),
]


def _missing_dependencies(modules: list[str] | None = None) -> list[str]:
    """Paquetes obligatorios que no se pueden importar en este intérprete."""
    import importlib.util

    wanted = [(m, p) for m, p in _REQUIRED if modules is None or m in modules]
    missing = []
    for module, package in wanted:
        try:
            found = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            missing.append(package)
    return missing


def _help_formatter() -> Any:
    """La ayuda con ``rich-argparse`` en una terminal interactiva; si no, la de
    siempre."""
    if not _interactive(sys.stdout):
        return ScavengrHelpFormatter
    from rich_argparse import RawDescriptionRichHelpFormatter

    class ScavengrRichHelpFormatter(RawDescriptionRichHelpFormatter):
        """Ayuda con color: comandos y opciones en el acento ámbar."""

        styles = {
            **RawDescriptionRichHelpFormatter.styles,
            "argparse.args": _ACENTO,
            "argparse.groups": f"bold {_ACENTO}",
            "argparse.prog": f"bold {_ACENTO}",
            "argparse.metavar": "cyan",
        }
        # Los textos de ayuda son texto, no marcado de rich
        text_markup = False
        help_markup = False

        def add_usage(
            self, usage: Any, actions: Any, groups: Any, prefix: Any = None
        ) -> None:
            super().add_usage(
                usage, actions, groups, "Uso: " if prefix is None else prefix
            )

    return ScavengrRichHelpFormatter


def _help_in_spanish(parser: argparse.ArgumentParser) -> None:
    """Los textos que argparse trae en inglés ("options", "show this help…"), en
    español, en el parser y en todos sus subcomandos."""
    parser._optionals.title = "opciones"
    parser._positionals.title = "argumentos"
    for action in parser._actions:
        if isinstance(action, argparse._HelpAction):
            action.help = "Muestra esta ayuda y sale."
        if isinstance(action, argparse._SubParsersAction):
            for sub in set(action.choices.values()):
                _help_in_spanish(sub)


# ===================================================================
# SALIDA A CONSOLA
# ===================================================================


class Console:
    """Salida de la CLI para la persona que la usa.

    Los resultados van a stdout y los avisos y errores a stderr, cada mensaje una sola
    vez. El color se decide por stream con `supports_color` (``NO_COLOR``,
    ``FORCE_COLOR``, ``SCAVENGR_FORCE_COLOR`` y si hay terminal).

    Con ``rich_out``/``rich_err`` (una terminal interactiva, ver `_interactive`), los
    resúmenes salen en tablas, los avisos y errores en paneles y la extracción con
    progreso. Sin ellos, cada método escribe exactamente la línea de texto de siempre.
    """

    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

    def __init__(
        self,
        color_out: bool = False,
        color_err: bool = False,
        rich_out: bool = False,
        rich_err: bool = False,
    ) -> None:
        self.color_out = color_out
        self.color_err = color_err
        self.rich_out = rich_out
        self.rich_err = rich_err
        self._rich_consoles: dict[tuple[bool, int], Any] = {}

    def _write(self, stream: Any, text: str, style: str, color: bool) -> None:
        text = _visible(text)
        stream.write(f"{style}{text}{self.RESET}\n" if color and style else f"{text}\n")
        stream.flush()

    # --- rich (solo en una terminal interactiva) ---------------------------------

    def _rich(self, err: bool) -> Any:
        """La consola de rich del stream actual (stdout o stderr)."""
        stream = sys.stderr if err else sys.stdout
        key = (err, id(stream))
        if key not in self._rich_consoles:
            from rich.console import Console as RichConsole
            from rich.theme import Theme

            self._rich_consoles[key] = RichConsole(
                file=stream,
                theme=Theme(_TEMA),
                highlight=False,
                emoji=False,
                force_terminal=True,
            )
        return self._rich_consoles[key]

    @staticmethod
    def _unicode(err: bool) -> bool:
        """True si el stream escribe UTF-8; si no (cp1252), marcos y progreso en
        ASCII."""
        stream = sys.stderr if err else sys.stdout
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        return encoding.startswith("utf")

    def _box(self, err: bool) -> Any:
        from rich import box

        return box.ROUNDED if self._unicode(err) else box.ASCII

    def _panel(self, err: bool, title: str, lines: Sequence[str], style: str) -> None:
        from rich.panel import Panel

        body = _safe_text("\n".join(lines))
        self._rich(err).print(
            Panel(
                body,
                title=_safe_text(title, style=style),
                title_align="left",
                border_style=style,
                box=self._box(err),
                expand=False,
            )
        )

    # --- mensajes ----------------------------------------------------------------

    def info(self, message: str) -> None:
        """Mensaje informativo (stdout, sin color)."""
        if self.rich_out:
            self._rich(False).print(_safe_text(message))
            return
        self._write(sys.stdout, message, "", self.color_out)

    def success(self, message: str) -> None:
        """Resultado de un comando que terminó bien (stdout, en verde)."""
        if self.rich_out:
            self._rich(False).print(_safe_text(message, style="exito"))
            return
        self._write(sys.stdout, message, self.GREEN, self.color_out)

    def warning(self, message: str) -> None:
        """Aviso que no detiene el comando (stderr, en amarillo)."""
        self.warnings([message])

    def warnings(self, messages: Sequence[str]) -> None:
        """Avisos: un panel en la terminal; sin ella, una línea ``Aviso:`` por cada
        uno."""
        if not messages:
            return
        if self.rich_err:
            self._panel(True, "Avisos", [f"- {m}" for m in messages], "aviso")
            return
        for message in messages:
            self._write(sys.stderr, f"Aviso: {message}", self.YELLOW, self.color_err)

    def errors(self, messages: Sequence[str]) -> None:
        """Errores: un panel en la terminal; sin ella, una línea ``Error:`` por cada
        uno."""
        if not messages:
            return
        if self.rich_err:
            self._panel(True, "Errores", [f"- {m.rstrip()}" for m in messages], "error")
            return
        for message in messages:
            self._write(
                sys.stderr,
                f"Error: {message.rstrip()}",
                self.BOLD + self.RED,
                self.color_err,
            )

    def failure(self, message: str) -> None:
        """El veredicto final de un comando que falló (``DBML inválido: …``)."""
        if self.rich_err:
            self._rich(True).print(_safe_text(message.rstrip(), style="error"))
            return
        self._write(
            sys.stderr,
            f"Error: {message.rstrip()}",
            self.BOLD + self.RED,
            self.color_err,
        )

    def summary(self, plain: str, title: str, rows: Sequence[tuple[str, str]]) -> None:
        """Resumen de un comando que terminó bien.

        En la terminal, ``title`` y una tabla con ``rows``; sin ella, la línea ``plain``
        de siempre.
        """
        if not self.rich_out:
            self.success(plain)
            return
        from rich.table import Table

        table = Table(show_header=False, box=self._box(False), padding=(0, 1))
        table.add_column(style="tenue")
        table.add_column(justify="right", style="acento")
        for label, value in rows:
            table.add_row(_safe_text(label), _safe_text(str(value)))
        console = self._rich(False)
        console.print(_safe_text(title, style="exito"))
        console.print(table)

    def table(
        self,
        plain_lines: Sequence[str],
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
    ) -> None:
        """Una tabla en la terminal; sin ella, ``plain_lines`` una por línea."""
        if not self.rich_out:
            for line in plain_lines:
                self.info(line)
            return
        from rich.table import Table

        table = Table(box=self._box(False), header_style="acento")
        for header in headers:
            table.add_column(header)
        for row in rows:
            table.add_row(*(_safe_text(str(cell)) for cell in row))
        self._rich(False).print(table)

    @contextmanager
    def status(self, message: str) -> Iterator[Callable[[str], None]]:
        """Progreso en la terminal (se borra al terminar); sin ella, nada.

        Entrega una función para cambiar el paso en curso.
        """
        if not self.rich_err:
            yield lambda _message: None
            return

        spinner = "dots" if self._unicode(True) else "line"
        with self._rich(True).status(
            _safe_text(message), spinner=spinner, spinner_style="acento"
        ) as current:
            yield lambda new: current.update(_safe_text(new))

    def details(
        self, title: str, rows: Sequence[tuple[str, str]], banner: str = ""
    ) -> None:
        """Una ficha de datos.

        En la terminal, ``banner`` (si lo hay) en el acento, ``title`` y una tabla; sin
        ella, ``title`` y una línea ``etiqueta: valor`` por dato.
        """
        if not self.rich_out:
            self.info(title)
            for label, value in rows:
                self.info(f"{label}: {value}")
            return
        from rich.table import Table

        console = self._rich(False)
        if banner:
            console.print(_safe_text(banner, style="acento"), end="")
        console.print(_safe_text(title, style="bold"))
        table = Table(show_header=False, box=self._box(False), padding=(0, 1))
        table.add_column(style="tenue")
        table.add_column()
        for label, value in rows:
            table.add_row(_safe_text(label), _safe_text(value))
        console.print(table)

    def dbml_excerpt(self, path: str, line: int, column: int | None) -> None:
        """En la terminal, las líneas del DBML alrededor de un error, con la del error
        marcada y un ``^`` bajo la columna. Sin terminal, nada (la línea y la columna
        ya van en el mensaje)."""
        if not self.rich_err:
            return
        try:
            source = input_limits.read_dbml(path, encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeDecodeError, ScavengrError):
            return
        from rich.text import Text

        first, last = max(1, line - 2), min(len(source), line + 2)
        width = len(str(last))
        text = Text()
        for number in range(first, last + 1):
            content = source[number - 1] if number <= len(source) else ""
            marker = ">" if number == line else " "
            style = "error" if number == line else "tenue"
            text.append(f"{marker} {number:>{width}} | ", style=style)
            text.append(
                f"{_visible(content)}\n", style="" if number != line else "bold"
            )
            if number == line and column:
                text.append(" " * (width + 5 + column - 1) + "^\n", style="error")
        self._rich(True).print(text, end="")

    def security(self, messages: list[str]) -> None:
        """Avisos de seguridad en un recuadro (stderr), para que no se pierdan.

        Sin terminal, el marco usa solo caracteres ASCII, así se ve igual en cualquier
        consola; en la terminal, un panel rojo.
        """
        if self.rich_err:
            from rich import box
            from rich.panel import Panel

            self._rich(True).print(
                Panel(
                    _safe_text("\n\n".join(messages)),
                    title=_safe_text("AVISO DE SEGURIDAD", style="error"),
                    title_align="left",
                    border_style="error",
                    box=box.HEAVY if self._unicode(True) else box.ASCII,
                    expand=False,
                )
            )
            return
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
        self.errors([message])

    def welcome(self, banner: str, title: str, lines: Sequence[str]) -> None:
        """La bienvenida del primer uso (stderr): el nombre y un panel con ``lines``."""
        if not self.rich_err:
            for line in [title, *lines]:
                self._write(sys.stderr, line, "", False)
            return
        from rich.panel import Panel

        console = self._rich(True)
        console.print(_safe_text(banner, style="acento"), end="")
        console.print(
            Panel(
                _safe_text("\n".join(lines)),
                title=_safe_text(title, style="bold"),
                title_align="left",
                border_style="acento",
                box=self._box(True),
                expand=False,
            )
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
    # Marca para reemplazarlo en otra ejecución; Handler no declara el atributo
    setattr(handler, "_scavengr_cli", True)  # noqa: B010
    package.addHandler(handler)


def _console_output_codepage() -> int:
    """Página de códigos de salida de la consola de Windows; 0 sin consola o fuera de
    Windows."""
    if sys.platform != "win32":
        return 0
    import ctypes

    try:
        return int(ctypes.windll.kernel32.GetConsoleOutputCP())
    except (AttributeError, OSError):
        return 0


def _redirected_encoding() -> str | None:
    """Codificación para la salida redirigida en Windows, o None para dejar la de
    Python.

    Con la salida redirigida, Python escribe en la página ANSI (cp1252), pero PowerShell
    lee la salida de un programa con la página de la consola (cp850 en español) y
    ``scavengr ... 2> errores.txt`` guardaba "configuraci¾n" (N29). Escribir en la
    página de la consola es lo que entienden PowerShell, ``type`` y ``more``. Si quien
    ejecuta pide una codificación (``PYTHONIOENCODING``, ``PYTHONUTF8=1`` o
    ``-X utf8``), manda la suya.
    """
    utf8_option = getattr(sys, "_xoptions", {}).get("utf8")
    if (
        os.environ.get("PYTHONIOENCODING")
        or os.environ.get("PYTHONUTF8") == "1"
        or utf8_option in (True, "1")
    ):
        return None
    codepage = _console_output_codepage()
    if not codepage:
        return None
    name = "utf-8" if codepage == 65001 else f"cp{codepage}"
    try:
        return codecs.lookup(name).name
    except LookupError:
        return None


def _ensure_encodable_streams() -> None:
    """Prepara stdout y stderr para escribir sin romper.

    En una consola que no es UTF-8 (cp1252 en Windows), lo que no se puede escribir sale
    como ``?`` en lugar de abortar con UnicodeEncodeError (N2). Con la salida redirigida
    en Windows, escribe en la página de la consola (N29); solo en los flujos del
    proceso, no en los que pone quien llama a ``main()`` para capturar la salida.
    """
    redirected = _redirected_encoding()
    own_streams = (sys.__stdout__, sys.__stderr__)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        own = any(stream is candidate for candidate in own_streams)
        try:
            if redirected and own and not stream.isatty():
                reconfigure(encoding=redirected, errors="replace")
            elif encoding != "utf8":
                reconfigure(errors="replace")
        except (ValueError, OSError):
            pass


# ===================================================================
# CLASE PRINCIPAL DEL CLI
# ===================================================================


def _input_kind(path: str) -> str:
    """``Catálogo`` para un ``.json``; ``DBML`` para lo demás (D5)."""
    return "Catálogo" if is_catalog_path(path) else "DBML"


def _input_label(path: str) -> str:
    """Cómo se nombra la entrada en "no encontrado": ``Catálogo`` o ``Archivo
    DBML``."""
    return "Catálogo" if is_catalog_path(path) else "Archivo DBML"


def _plural(count: int, singular: str, plural: str) -> str:
    """``1 tabla`` / ``2 tablas`` / ``1,234 bytes``."""
    return f"{count:,} {singular if count == 1 else plural}"


def _size(size_bytes: int) -> str:
    """``1.2 KB`` / ``3.4 MB``."""
    if size_bytes < 1024:
        return f"{size_bytes} bytes"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def _describe_entry(entry: dict[str, Any]) -> str:
    """Una línea por entrada de la caché: base, antigüedad y estado."""
    return "  ".join(_entry_parts(entry))


def _entry_parts(entry: dict[str, Any]) -> tuple[str, str, str, str]:
    """Base, antigüedad, estado y tamaño de una entrada de la caché."""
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
    return name, when, state, _size(entry["size_bytes"])


def _driver(module: str, package: str, extra: str) -> str:
    """Versión del driver de un motor, o cómo instalarlo si falta."""
    import importlib

    try:
        loaded = importlib.import_module(module)
    except ModuleNotFoundError as e:
        if e.name in (module, module.split(".")[0]):
            return f"no instalado ({_add_driver_hint(extra)})"
        return f"instalado, pero no carga: falta el módulo {e.name}"
    except ImportError as e:
        # El paquete está, pero no carga: le falta una biblioteca del sistema. Python
        # da aquí name=<el módulo> igual que si faltara, así que solo el tipo lo
        # distingue
        # En una línea: en macOS el error de dlopen trae varias, e info da una por dato
        detail = f"instalado, pero no carga: {' '.join(str(e).split())}"
        if "odbc" in str(e).lower():
            detail += (
                " (instala unixODBC y el driver ODBC de Microsoft: "
                "https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server)"
            )
        return detail
    version = getattr(loaded, "__version__", None) or getattr(loaded, "version", "")
    return f"{package} {str(version).split()[0]}".strip()


def _site_dirs(prefix: Path) -> list[Path]:
    """Las carpetas site-packages típicas de una instalación con raíz ``prefix``."""
    patterns = ["Lib/site-packages", "lib/python*/site-packages", "site-packages"]
    return [d for pattern in patterns for d in prefix.glob(pattern) if d.is_dir()]


def _installation(launcher: Path) -> tuple[Path | None, str | None, Path]:
    """De un lanzador ``scavengr`` del PATH: (site-packages, versión, raíz).

    Lee la versión del ``dist-info`` que pip deja junto a la instalación, sin
    ejecutar nada. Los lanzadores de pipx (enlaces) se siguen hasta su venv.
    """
    real = launcher.resolve()
    prefix = real.parent.parent  # <raíz>/Scripts/scavengr.exe o <raíz>/bin/scavengr
    for site_dir in _site_dirs(prefix):
        for info in sorted(site_dir.glob("scavengr-*.dist-info")):
            version = None
            try:
                for line in (
                    (info / "METADATA").read_text(encoding="utf-8").splitlines()
                ):
                    if line.startswith("Version:"):
                        version = line.split(":", 1)[1].strip()
                        break
            except OSError:
                pass
            source = _editable_source(info)
            if version and source:
                version += f", editable desde {source}"
            return site_dir, version, prefix
    return None, None, prefix


def _editable_source(info: Path) -> str | None:
    """La carpeta de origen si la instalación es editable (``pip install -e``)."""
    import json
    from urllib.parse import unquote, urlparse

    try:
        data = json.loads((info / "direct_url.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not data.get("dir_info", {}).get("editable"):
        return None
    url = urlparse(data.get("url", ""))
    path = unquote(url.path)
    if os.name == "nt" and path.startswith("/") and len(path) > 2 and path[2] == ":":
        path = path[1:]
    return str(Path(path)) if url.scheme == "file" else data.get("url")


def _uninstall_hint(prefix: Path, launcher: Path) -> str:
    """El comando para quitar la instalación de ``prefix``."""
    if "pipx" in str(launcher.resolve()).lower():
        return "pipx uninstall scavengr"
    for candidate in ("python.exe", "Scripts/python.exe", "bin/python3", "bin/python"):
        python = prefix / candidate
        if python.is_file():
            return f"{python} -m pip uninstall scavengr"
    return f"pip uninstall scavengr (con el Python de {prefix})"


def _launchers() -> list[Path]:
    """Los ``scavengr`` del PATH, en orden y sin repetir."""
    found: list[Path] = []
    seen = set()
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if not folder:
            continue
        for name in ("scavengr.exe", "scavengr"):
            candidate = Path(folder) / name
            if candidate.is_file():
                key = os.path.normcase(str(candidate.resolve()))
                if key not in seen:
                    seen.add(key)
                    found.append(candidate)
                break
    return found


def _is_this_installation(launcher: Path) -> bool:
    """True si el lanzador pertenece al intérprete que está corriendo."""
    site_dir, _version, prefix = _installation(launcher)
    running = {os.path.normcase(str(Path(p).resolve())) for p in sys.path if p}
    if site_dir is not None:
        return os.path.normcase(str(site_dir.resolve())) in running
    return os.path.normcase(str(prefix)) == os.path.normcase(
        str(Path(sys.prefix).resolve())
    )


def _installation_report() -> tuple[list[tuple[str, str]], list[str]]:
    """Filas y avisos de ``info`` sobre esta instalación y las demás del PATH."""
    import scavengr

    rows: list[tuple[str, str]] = []
    warnings: list[str] = []

    in_venv = sys.prefix != sys.base_prefix
    rows.append(
        (
            "Entorno",
            f"venv en {sys.prefix}" if in_venv else f"fuera de un venv ({sys.prefix})",
        )
    )
    package_dir = Path(scavengr.__file__).resolve().parent
    inside = (
        str(package_dir).lower().startswith(str(Path(sys.prefix).resolve()).lower())
    )
    rows.append(
        (
            "Paquete",
            f"{package_dir}"
            + (
                ""
                if inside
                else " (fuera de este entorno: código fuente o instalación editable)"
            ),
        )
    )
    missing = _missing_dependencies()
    rows.append(
        (
            "Dependencias",
            "completas"
            if not missing
            else f"faltan {', '.join(missing)} (reinstala Scavengr en este entorno: "
            "pip install scavengr, o pip install -e . desde el repositorio)",
        )
    )

    launchers = _launchers()
    if not launchers:
        command = "no está en el PATH (usa python -m scavengr)"
    else:
        first = launchers[0]
        command = str(first)
        if not _is_this_installation(first):
            _site, version, _prefix = _installation(first)
            command += f" (otra instalación{f', versión {version}' if version else ''})"
            warnings.append(
                f"El comando 'scavengr' de tu PATH ejecuta otra instalación ({first}), "
                f"no esta. Para usar esta: {sys.executable} -m scavengr, "
                "o quita la otra."
            )
    for launcher in launchers:
        if _is_this_installation(launcher):
            continue
        _site, version, prefix = _installation(launcher)
        warnings.append(
            f"Hay otra instalación de Scavengr en el PATH: {launcher} "
            f"(versión {version or 'desconocida'}). Para quitarla: "
            f"{_uninstall_hint(prefix, launcher)}"
        )

    legacy = Path.cwd() / ".scavengr_cache"
    if legacy.is_dir():
        warnings.append(
            f"Hay una caché de una versión anterior en {legacy}; "
            "'scavengr cache clear' la borra."
        )
    return [*rows, ("Comando scavengr", command)], warnings


def _environment_info() -> tuple[list[tuple[str, str]], list[str]]:
    """Los datos de ``scavengr info`` y sus avisos.

    De la configuración solo se dice qué archivos se cargarían, nunca su contenido.
    """
    from scavengr.infrastructure.cache.metadata_cache import default_cache_dir

    install_rows, warnings = _installation_report()

    sql_server = _driver("pyodbc", "pyodbc", "mssql")
    if sql_server.startswith("pyodbc"):
        import pyodbc

        odbc = [d for d in pyodbc.drivers() if "SQL Server" in d]
        sql_server += (
            f" ({', '.join(odbc)})" if odbc else " (sin drivers ODBC de SQL Server)"
        )

    try:
        from scavengr.config.env_config import EnvConfigManager

        files = EnvConfigManager(None).loaded_files
        config = (
            ", ".join(files)
            if files
            else "variables del proceso (no hay archivos .env)"
        )
    except ConfigError as e:
        config = f"no se pudo leer: {e}"
    except ImportError as e:
        config = f"no se puede leer: falta una dependencia ({e.name})"

    try:
        from importlib.metadata import metadata

        meta = metadata("scavengr")
        license_name = (
            meta.get_all("License-Expression") or meta.get_all("License") or ["-"]
        )[0]
    except Exception:  # noqa: BLE001 - sin metadatos (copia sin instalar), se dice
        license_name = "desconocida (Scavengr no está instalado como paquete)"

    command_row = install_rows.pop()
    return [
        ("Python", f"{platform.python_version()} ({platform.python_implementation()})"),
        *install_rows,
        ("Sistema", platform.platform()),
        ("PostgreSQL", _driver("psycopg2", "psycopg2", "postgres")),
        (
            "MySQL/MariaDB",
            _driver("mysql.connector", "mysql-connector-python", "mysql"),
        ),
        ("SQL Server", sql_server),
        command_row,
        ("Configuración", config),
        ("Caché", str(default_cache_dir())),
        ("Documentación", _DOCS_URL),
        ("Fuentes legales", _LEGAL_URL),
        ("Repositorio", _REPO_URL),
        ("Licencia", license_name),
    ], warnings


def default_config_dir() -> Path:
    """Carpeta de configuración del usuario para la CLI.

    ``SCAVENGR_CONFIG_DIR`` si está definida; si no, la del sistema:
    ``%APPDATA%\\Scavengr`` en Windows, ``~/Library/Application Support/Scavengr`` en
    macOS y
    ``$XDG_CONFIG_HOME/scavengr`` (o ``~/.config/scavengr``) en Linux. Hoy solo guarda
    la marca de la bienvenida.

    Returns:
        Path: La carpeta (no se crea aquí).

    Raises:
        ConfigError: Si ``SCAVENGR_CONFIG_DIR`` usa una variable que no está definida.
    """
    configured = os.environ.get("SCAVENGR_CONFIG_DIR")
    if configured:
        return Path(expand_path(configured, "SCAVENGR_CONFIG_DIR"))
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return (
            Path(base) if base else Path.home() / "AppData" / "Roaming"
        ) / "Scavengr"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Scavengr"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else Path.home() / ".config") / "scavengr"


# Drivers de cada motor: (módulo que se importa, nombre del motor, extra que lo instala)
_ENGINES = [
    ("psycopg2", "PostgreSQL", "postgres"),
    ("mysql.connector", "MySQL/MariaDB", "mysql"),
    ("pyodbc", "SQL Server", "mssql"),
]


def _installed_engines() -> list[str]:
    """Los motores con su driver instalado (sin importarlos)."""
    import importlib.util

    found = []
    for module, name, _extra in _ENGINES:
        try:
            installed = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            installed = False
        if installed:
            found.append(name)
    return found


def _add_driver_hint(extra: str) -> str:
    """La orden para agregar el driver de ``extra`` a esta instalación.

    pipx y uv instalan Scavengr en un entorno propio, donde ``pip install`` no llega:
    se reinstala con su gestor, repitiendo los extras que ya están para no quitarlos.
    """
    parts = [part.lower() for part in Path(sys.prefix).parts]
    if "pipx" in parts:
        manager = "pipx install --force"
    elif "uv" in parts and "tools" in parts:
        manager = "uv tool install --force"
    else:
        return f'pip install "scavengr[{extra}]"'
    installed = set(_installed_engines())
    extras = [e for _module, name, e in _ENGINES if name in installed or e == extra]
    return f'{manager} "scavengr[{",".join(extras)}]"'


def _welcome_disabled() -> bool:
    """True si ``SCAVENGR_NO_WELCOME`` pide omitir la bienvenida."""
    value = os.environ.get("SCAVENGR_NO_WELCOME", "").strip().lower()
    return value not in ("", "0", "false", "no")


def _welcome(console: Console) -> None:
    """La bienvenida del primer uso, solo en una terminal interactiva.

    Se recuerda con la marca ``welcome`` en `default_config_dir`, que guarda solo la
    versión y la fecha. Si no se puede guardar, la bienvenida lo dice.
    """
    if _welcome_disabled() or not (console.rich_out and console.rich_err):
        return
    try:
        marker = default_config_dir() / "welcome"
    except ConfigError as e:
        # Antes del comando y fuera de su manejo de errores: se avisa y el comando sigue
        console.warning(f"No se muestra la bienvenida: {e}")
        return
    if marker.exists():
        return
    from datetime import date

    unsaved = ""
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        with open(marker, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(f"version: {__version__}\nfecha: {date.today().isoformat()}\n")
    except OSError as e:
        unsaved = f"No se pudo guardar que ya la viste ({e}), así que saldrá otra vez."

    engines = _installed_engines()
    lines = [
        "Para empezar:",
        "  1. scavengr init                      crea un .env de ejemplo",
        "  2. scavengr extract -o esquema.dbml   lee la base y escribe el DBML",
        "  3. scavengr info                      revisa la instalación y los drivers",
        "",
        "Solo lee la estructura de la base (tablas, columnas, llaves e índices), "
        "nunca el "
        "contenido de las tablas, y abre la sesión en solo lectura cuando el motor lo "
        "permite.",
        f"Drivers instalados: {', '.join(engines)}"
        if engines
        else "No hay ningún driver de base de datos instalado: "
        "'scavengr info' dice cómo "
        "instalar el de tu motor.",
        f"Documentación: {_DOCS_URL}",
        "",
        unsaved or "Este mensaje sale solo la primera vez.",
        "Para no verlo nunca: SCAVENGR_NO_WELCOME=1.",
    ]
    console.welcome(_BANNER, f"Scavengr {__version__} - {_TAGLINE}", lines)


def _generation_config(env_manager: Any) -> dict[str, Any]:
    """El contexto de las salidas (sistema de origen y prefijo de archivo)."""
    config: dict[str, Any] = env_manager.get_generation_config()
    return config


def _legacy_cache() -> Any | None:
    """La caché de versiones anteriores (``.scavengr_cache/`` en el directorio
    actual)."""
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

    def __init__(self, console: Console | None = None) -> None:
        self.version: str = __version__
        self.console: Console = console or Console()

    def _fail(self, message: str) -> bool:
        """Muestra un error y deja el detalle (traza) para --verbose."""
        self.console.error(message)
        logger.debug("Detalle del error", exc_info=True)
        return False

    def _load_rules(self, args: argparse.Namespace, env_manager: Any) -> Any:
        """Las reglas propias, o ``None`` si no hay; dice cuáles se cargaron.

        Raises:
            FileNotFoundError, InputTooLarge, InvalidRules: Si un archivo no existe,
                pesa demasiado o no es válido (el mensaje dice el archivo y la línea).
        """
        paths = _rule_paths(args, env_manager)
        if not paths:
            return None
        from scavengr.rules import load_rules

        rules = load_rules(paths)
        self.console.info(f"Reglas: {', '.join(rules.packages)}")
        return rules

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
            self.console.info(
                "Configuración: variables del proceso (no hay archivos .env)"
            )

        try:
            validation: dict[str, Any] = env_manager.validate_config()
            if not validation["valid"]:
                for issue in validation["issues"]:
                    self.console.error(issue)
                if not env_manager.loaded_files:
                    self.console.info(
                        "Crea un archivo de configuración con 'scavengr init' "
                        "o indica uno con --env-file."
                    )
                return False

            self.console.warnings(
                validation["warnings"] + env_manager.retired_warnings()
            )

            db_config: dict[str, Any] = env_manager.get_db_config()
            generation_config: dict[str, Any] = _generation_config(env_manager)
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
            self.console.warning(
                "--force-refresh requiere --cache; se activa la caché."
            )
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
            rules = self._load_rules(args, env_manager)
            sample = _sample_options(args, env_manager)
        except Exception as e:
            return self._fail(str(e))
        if sample is not None:
            self.console.info(
                f"Muestreo: hasta {sample.rows} filas por tabla, {sample.timeout:g} s "
                "por consulta. Necesita permiso SELECT sobre las tablas y guarda solo "
                "conteos de patrones, nunca valores."
            )

        try:
            from scavengr.application import ExtractionResult, ExtractMetadata

            with self.console.status("Preparando la extracción…") as step:
                use_case: ExtractMetadata = ExtractMetadata(
                    db_config,
                    generation_config,
                    use_cache=use_cache,
                    force_refresh=force_refresh,
                    progress=step,
                    rules=rules,
                    sample=sample,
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
        self.console.warnings(result.warnings)

        origen = ", desde la caché" if result.from_cache else ""
        written = "Catálogo" if is_catalog_path(result.output_path) else "DBML"
        self.console.summary(
            f"{written} generado: {result.output_path} "
            f"({_plural(result.tables_count, 'tabla', 'tablas')}, "
            f"{_plural(result.columns_count, 'columna', 'columnas')}, "
            f"{_plural(result.relationships_count, 'relación', 'relaciones')}, "
            f"{_plural(result.file_size, 'byte', 'bytes')}{origen})",
            f"{written} generado: {result.output_path}"
            + (" (desde la caché)" if result.from_cache else ""),
            [
                ("Tablas", str(result.tables_count)),
                ("Columnas", str(result.columns_count)),
                ("Relaciones", str(result.relationships_count)),
                ("Índices", str(result.indexes_count)),
                ("Tamaño", _size(result.file_size)),
            ],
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
            "sin_tablas": 0,
        }

        for warning in warnings:
            msg = warning.message.lower()
            if "no tiene primary key" in msg:
                categories["sin_pk"] += 1
            elif "no se encontraron tablas" in msg:
                categories["sin_tablas"] += 1

        # Construir resumen
        parts = []
        if categories["sin_pk"] > 0:
            parts.append(_plural(categories["sin_pk"], "tabla sin PK", "tablas sin PK"))
        if categories["sin_tablas"] > 0:
            parts.append("esquema vacío")

        total = _plural(
            len(warnings), "advertencia encontrada", "advertencias encontradas"
        )
        if not parts:
            return total

        return f"{total} ({', '.join(parts)})"

    def validate_command(self, args: argparse.Namespace) -> bool:
        """Comando para validar archivos DBML usando caso de uso."""
        try:
            input_path: Path = validate_file_exists(
                args.input, _input_label(args.input)
            )

            from scavengr.application import ValidateDBML, ValidationResult

            use_case: ValidateDBML = ValidateDBML()
            result: ValidationResult = use_case.execute(str(input_path))
        except Exception as e:
            return self._fail(str(e))

        if not result.is_valid:
            messages = []
            located = None
            for error in result.get_errors():
                message = error.message
                column = getattr(error, "column", None)
                if error.line and isinstance(column, int):
                    message = f"Línea {error.line}, columna {column}: {message}"
                elif error.line:
                    message = f"Línea {error.line}: {message}"
                if error.line and located is None:
                    located = (error.line, column if isinstance(column, int) else None)
                messages.append(message)
            self.console.errors(messages)
            if located and not is_catalog_path(str(input_path)):
                self.console.dbml_excerpt(str(input_path), *located)
            errores = _plural(len(result.get_errors()), "error", "errores")
            self.console.failure(
                f"{_input_kind(str(input_path))} inválido: {input_path} ({errores})"
            )
            return False

        self.console.warnings([warning.message for warning in result.get_warnings()])

        kind = _input_kind(str(input_path))
        self.console.summary(
            f"{kind} válido: {input_path} "
            f"({_plural(result.tables_count, 'tabla', 'tablas')}, "
            f"{_plural(result.relationships_count, 'relación', 'relaciones')})",
            f"{kind} válido: {input_path}",
            [
                ("Tablas", str(result.tables_count)),
                ("Relaciones", str(result.relationships_count)),
            ],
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
            self.console.warnings(env_manager.retired_warnings())
            generation_config: dict[str, Any] = _generation_config(env_manager)

            from scavengr.application import DictionaryResult, GenerateDictionary

            rules = self._load_rules(args, env_manager)
            use_case: GenerateDictionary = GenerateDictionary(
                config=generation_config, rules=rules
            )
            result: DictionaryResult = use_case.execute(
                input_path=str(input_path),
                output_path=args.output,
                output_format=output_format,
            )
        except Exception as e:
            return self._fail(str(e))

        if not result.success:
            return self._fail(
                f"No se pudo generar el diccionario: {result.error_message}"
            )

        # Campos que no se pudieron calcular: el diccionario sale, pero no en silencio
        # (N16)
        self.console.warnings(result.warnings)

        counts = result.sensitivity_counts
        confianza = result.confidence_counts
        self.console.summary(
            f"Diccionario generado: {result.output_path} "
            f"({_plural(result.entries_count, 'entrada', 'entradas')}, "
            f"{result.format.upper()}, {_plural(result.file_size, 'byte', 'bytes')})",
            f"Diccionario generado: {result.output_path}",
            [
                ("Entradas", str(result.entries_count)),
                ("Formato", result.format.upper()),
                ("Tamaño", _size(result.file_size)),
                ("Sensibilidad crítica", str(counts.get("CRÍTICO", 0))),
                ("Sensibilidad alta", str(counts.get("ALTO", 0))),
                ("Sensibilidad media", str(counts.get("MEDIO", 0))),
                ("Sensibilidad baja", str(counts.get("BAJO", 0))),
                (
                    "Confianza",
                    f"alta {confianza.get('alta', 0)} · media "
                    f"{confianza.get('media', 0)} · baja {confianza.get('baja', 0)}",
                ),
            ],
        )
        return True

    def report_command(self, args: argparse.Namespace) -> bool:
        """Comando para generar informes avanzados usando caso de uso."""
        try:
            input_path: Path = validate_file_exists(
                args.input, _input_label(args.input)
            )

            from scavengr.application import GenerateReport, ReportResult
            from scavengr.config.env_config import EnvConfigManager

            env_manager = EnvConfigManager(getattr(args, "env_file", None))
            rules = self._load_rules(args, env_manager)
            use_case: GenerateReport = GenerateReport(version=self.version, rules=rules)
            result: ReportResult = use_case.execute(str(input_path), args.output)
        except Exception as e:
            return self._fail(str(e))

        if not result.success:
            return self._fail(result.error_message or "No se pudo generar el informe")

        # Lo que el catálogo no vio o el DBML trae y no se lee: nunca en silencio
        self.console.warnings(result.warnings)

        self.console.summary(
            f"Informe generado: {result.output_path} "
            f"({result.format.upper()}, "
            f"{_plural(result.tables_analyzed, 'tabla', 'tablas')}, "
            f"{_plural(result.columns_analyzed, 'columna', 'columnas')}, "
            f"calidad {result.quality_score}%)",
            f"Informe generado: {result.output_path}",
            [
                ("Formato", result.format.upper()),
                ("Tablas", str(result.tables_analyzed)),
                ("Columnas", str(result.columns_analyzed)),
                ("Calidad", f"{result.quality_score}%"),
            ],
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
                self.console.table(
                    [f"  {_describe_entry(entry)}" for entry in entries],
                    ["Base", "Antigüedad", "Estado", "Tamaño"],
                    [_entry_parts(entry) for entry in entries],
                )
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
                "Se borraron "
                f"{_plural(deleted, 'entrada vencida', 'entradas vencidas')} "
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

    def info_command(self, args: argparse.Namespace) -> bool:
        """Comando que muestra la versión, los drivers y dónde busca la
        configuración."""
        try:
            rows, warnings = _environment_info()
        except Exception as e:
            return self._fail(f"No se pudo reunir la información: {e}")
        self.console.details(
            f"Scavengr {self.version} - {_TAGLINE}", rows, banner=_BANNER
        )
        # Instalaciones que chocan, dependencias o restos: se avisan, nunca se tocan
        self.console.warnings(warnings)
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
                    f"Ya existe una configuración {config_type} en {env_path}. "
                    "¿Sobrescribir? (y/N): "
                )
                if response.lower() not in ["y", "yes", "sí", "s"]:
                    self.console.info("Inicialización cancelada; el archivo no cambió.")
                    return True

            # La misma plantilla que .env.example
            from scavengr.config.env_template import ENV_TEMPLATE

            env_content: str = ENV_TEMPLATE

            # Crear directorio si no existe
            os.makedirs(os.path.dirname(env_path), exist_ok=True)

            # Escribir archivo
            with open(env_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(env_content)
        except Exception as e:
            return self._fail(f"No se pudo crear la configuración: {e}")

        self.console.success(f"Configuración {config_type} creada: {env_path}")
        self.console.info("")
        self.console.info("Próximos pasos:")
        if config_type == "global":
            self.console.info(f"   1. Edita el archivo: {env_path}")
        else:
            self.console.info("   1. Edita el archivo .env de esta carpeta")
        self.console.info(
            "   2. Completa la conexión: DB_TYPE, DB_HOST, DB_NAME, DB_USER "
            "y DB_PASSWORD"
        )
        self.console.info("   3. Ejecuta: scavengr extract -o esquema.dbml")
        return True


def setup_argument_parser() -> argparse.ArgumentParser:
    """
    Configura y retorna el parser de argumentos CLI.

    Returns:
        ArgumentParser configurado con todos los comandos y opciones.
    """
    cli: ScavengrCLI = ScavengrCLI()
    # Con color en una terminal interactiva; en texto plano si no
    help_formatter = _help_formatter()

    # Parser principal con ejemplos
    examples: str = """
EJEMPLOS DE USO:

  Flujo completo (orden recomendado):
    scavengr init                                  # Configuración inicial (una vez)
    scavengr extract -o mi-esquema.dbml            # Extraer metadatos de la BD
    scavengr validate -i mi-esquema.dbml           # Validar estructura DBML
    scavengr dictionary -i mi-esquema.dbml -o dict.xlsx  # Generar diccionario
    scavengr report -i mi-esquema.dbml -o report.json    # Análisis detallado

  Comandos individuales:
    scavengr info                                  # Versión, drivers y configuración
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
        formatter_class=help_formatter,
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
    subparsers: Any = parser.add_subparsers(
        dest="command", title="comandos", help="Comandos disponibles"
    )

    # Comando extract
    extract_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.EXTRACT,
        help="Extraer metadatos de base de datos y generar DBML o el catálogo JSON",
        description="Extrae metadatos completos de la BD configurada en .env",
        epilog="""
EJEMPLOS:
  scavengr extract -o mi-bd.dbml                  # Salida en archivo especificado
  scavengr extract -o mi-bd.json                  # El catálogo scavengr.catalog/v2
  scavengr extract                                # Usa <prefijo>_extracted.dbml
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
  - Archivo DBML con tablas, columnas, relaciones e índices; con -o x.json, el
    catálogo scavengr.catalog/v2 en JSON, sin nada fuera
  - Resumen con el conteo de tablas, columnas y relaciones, y si salió de la caché
  - Con --verbose, el detalle de cada paso
        """,
        formatter_class=help_formatter,
    )
    extract_parser.add_argument(
        "-o",
        "--output",
        help=(
            "Archivo de salida: DBML, o el catálogo JSON si termina en .json (por "
            "defecto: <prefijo>_extracted.dbml)"
        ),
    )
    extract_parser.add_argument(
        "--env-file",
        help=(
            "Archivo .env a usar. Con esta opción no se leen .env.local, .env ni "
            "~/.scavengr.env; las variables del proceso completan lo que el "
            "archivo no defina"
        ),
    )
    extract_parser.add_argument(
        "--cache",
        action="store_true",
        help=(
            "Guarda los metadatos en la caché del usuario y los reutiliza durante "
            "24 horas (ver 'scavengr cache')"
        ),
    )
    extract_parser.add_argument(
        "--force-refresh",
        action="store_true",
        help=(
            "Invalida caché existente y reextrae desde BD (requiere --cache, útil "
            "cuando el esquema ha cambiado)"
        ),
    )
    _add_rules_argument(extract_parser)
    extract_parser.add_argument(
        "--sample",
        action="store_true",
        help=(
            "Muestrea los valores para afinar la sensibilidad: lee hasta 1000 filas "
            "por tabla (necesita permiso SELECT) y guarda solo conteos de patrones, "
            "nunca valores. Apagado por defecto"
        ),
    )
    extract_parser.add_argument(
        "--sample-rows",
        type=int,
        metavar="N",
        help="Con --sample, filas por tabla (1 a 10000; por defecto 1000)",
    )
    extract_parser.add_argument(
        "--sample-timeout",
        type=float,
        metavar="SEGUNDOS",
        help="Con --sample, tiempo límite de cada consulta (0.1 a 60; por defecto 5)",
    )

    # Comando validate
    validate_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.VALIDATE,
        help="Validar un archivo DBML o un catálogo JSON",
        description=(
            "Revisa estructura y relaciones de un archivo DBML, o un catálogo JSON "
            "contra scavengr.catalog/v2"
        ),
        epilog="""
EJEMPLOS:
  scavengr validate -i mi-esquema.dbml            # Validar
  scavengr validate -i mi-esquema.json            # Validar un catálogo JSON
  scavengr --verbose validate -i esquema.dbml     # Con detalles de cada validación

VALIDACIONES REALIZADAS:
  - Gramática completa de DBML (pydbml), con línea y columna del error
  - Tablas y columnas repetidas, tablas sin columnas
  - Índices vacíos o con columnas que la tabla no tiene
  - Relaciones hacia tablas o columnas que no existen, o de una columna
    hacia sí misma
  Coincide con el parser oficial (@dbml/core) en el corpus de pruebas.
  Advertencias: tablas sin PK, camelCase y tipos con espacios en PostgreSQL.
  Un catálogo JSON se valida contra scavengr.catalog/v2; advierte las tablas
  sin PK y lo que el catálogo no vio.

SALIDA:
  - Errores y advertencias
  - Estadísticas: tablas y relaciones
        """,
        formatter_class=help_formatter,
    )
    validate_parser.add_argument(
        "-i",
        "--input",
        required=True,
        help="Archivo DBML o catálogo JSON (.json) a validar",
    )

    # Comando dictionary
    dict_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.DICTIONARY,
        help="Generar diccionario de datos desde DBML o el catálogo JSON",
        description=(
            "Genera el diccionario de datos: una fila por columna con 21 campos"
        ),
        epilog="""
EJEMPLOS:
  scavengr dictionary -i esquema.dbml -o diccionario.xlsx   # Excel
  scavengr dictionary -i esquema.dbml -o diccionario.csv    # CSV
  scavengr dictionary -i esquema.dbml -o diccionario.json   # JSON
  scavengr dictionary -i esquema.json -o diccionario.xlsx   # Desde el catálogo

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
        formatter_class=help_formatter,
    )
    dict_parser.add_argument(
        "-i",
        "--input",
        required=True,
        help="Archivo DBML o catálogo JSON (.json) de entrada",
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
    _add_rules_argument(dict_parser)

    # Comando report
    report_parser: argparse.ArgumentParser = subparsers.add_parser(
        Commands.REPORT,
        help="Generar informe con análisis desde DBML o el catálogo JSON",
        description="Genera un informe de calidad del esquema",
        epilog="""
EJEMPLOS:
  scavengr report -i esquema.dbml -o reporte.xlsx      # Reporte Excel
  scavengr report -i esquema.dbml -o reporte.json      # Reporte JSON
  scavengr report -i esquema.json -o reporte.xlsx      # Desde el catálogo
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

  Estructura: tipo, comentario e índices de cada tabla

SALIDA:
  - .xlsx: Excel de 6 hojas (Resumen General, Calidad de Datos,
    Tipos de Datos, Seguridad, Recomendaciones, Estructura)
  - .json: JSON
  Con otra extensión, el comando falla sin escribir nada.
        """,
        formatter_class=help_formatter,
    )
    report_parser.add_argument(
        "-i",
        "--input",
        required=True,
        help="Archivo DBML o catálogo JSON (.json) de entrada",
    )
    report_parser.add_argument(
        "-o", "--output", required=True, help="Archivo de informe: .xlsx o .json"
    )
    _add_rules_argument(report_parser)

    # Comando init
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
        formatter_class=help_formatter,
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
        formatter_class=help_formatter,
    )
    init_parser.add_argument(
        "--global",
        action="store_true",
        dest="global_config",
        help="Crear configuración global en directorio home",
    )

    subparsers.add_parser(
        "info",
        help=(
            "Mostrar la versión, los drivers instalados y dónde busca la configuración"
        ),
        description=(
            "Muestra la versión de Scavengr y de Python, los drivers de cada motor, "
            "qué "
            "archivos .env se cargarían (nunca su contenido), la carpeta de la caché y "
            "los enlaces a la documentación"
        ),
        epilog="""
EJEMPLOS:
  scavengr info                     # Para revisar el entorno o adjuntarlo a un reporte
        """,
        formatter_class=help_formatter,
    )

    _help_in_spanish(parser)
    return parser


def execute_command(
    command: str, args: argparse.Namespace, console: Console | None = None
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

    command_map: dict[str, Any] = {
        Commands.EXTRACT: cli.extract_command,
        Commands.VALIDATE: cli.validate_command,
        Commands.DICTIONARY: cli.dictionary_command,
        Commands.REPORT: cli.report_command,
        "init": cli.init_command,
        "cache": cli.cache_command,
        "info": cli.info_command,
    }

    command_func: Callable[[argparse.Namespace], bool] | None = command_map.get(command)
    if not command_func:
        raise ProcessingError("comando", f"Comando desconocido: {command}")

    result: bool = command_func(args)
    return result


def _add_rules_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--rules",
        action="append",
        metavar="ARCHIVO",
        help=(
            "Reglas de clasificación propias (YAML scavengr.rules/v1), que se suman a "
            "las incluidas; se puede repetir. Reemplaza a SCAVENGR_RULES del .env"
        ),
    )


def _sample_options(args: argparse.Namespace, env_manager: Any) -> Any:
    """Las opciones del muestreo (``--sample``), o ``None`` si no se pidió. Los
    flags mandan sobre SCAVENGR_SAMPLE_ROWS y SCAVENGR_SAMPLE_TIMEOUT.

    Raises:
        ConfigError: Si un límite está fuera de rango o se pasa sin --sample.
    """
    rows = getattr(args, "sample_rows", None)
    timeout = getattr(args, "sample_timeout", None)
    if not getattr(args, "sample", False):
        if rows is not None or timeout is not None:
            raise ConfigError("--sample-rows y --sample-timeout van con --sample")
        return None
    from scavengr.sampling import SampleOptions

    env_rows, env_timeout = env_manager.get_sample_limits()
    rows = rows if rows is not None else env_rows
    timeout = timeout if timeout is not None else env_timeout
    return SampleOptions(
        rows=rows if rows is not None else 1000,
        timeout=timeout if timeout is not None else 5.0,
    )


def _rule_paths(args: argparse.Namespace, env_manager: Any) -> list[str]:
    """Los archivos de reglas: los de --rules o, si no hay, los de SCAVENGR_RULES."""
    if getattr(args, "rules", None):
        return [expand_path(p, "Archivo de reglas (--rules)") for p in args.rules]
    return list(env_manager.get_rule_paths()) if env_manager is not None else []


# Argumentos que son rutas, con el nombre que ve el usuario en los mensajes
_PATH_ARGS = (
    ("input", "Archivo de entrada (-i)"),
    ("output", "Archivo de salida (-o)"),
    ("env_file", "Archivo de configuración (--env-file)"),
)


def _expand_path_args(args: argparse.Namespace) -> None:
    """Expande las variables de entorno y ``~`` de las rutas de los argumentos (N31).

    Raises:
        ConfigError: Si una ruta usa una variable que no está definida.
    """
    for name, what in _PATH_ARGS:
        value = getattr(args, name, None)
        if value:
            setattr(args, name, expand_path(value, what))


def main(argv: list[str] | None = None) -> int:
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
        color_out=supports_color(sys.stdout),
        color_err=supports_color(sys.stderr),
        rich_out=_interactive(sys.stdout),
        rich_err=_interactive(sys.stderr),
    )
    _configure_logging(args.verbose, console)
    logger.debug(f"Argumentos: {vars(args)}")
    _welcome(console)

    if not args.command:
        parser.print_help()
        return 1

    try:
        _expand_path_args(args)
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
