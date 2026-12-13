"""scavengr.infrastructure.parsers.dbml_syntax
=============================================

Revisión del DBML con la gramática completa del lenguaje, usando pydbml (A4).

El parser propio (``DBMLParser``) es tolerante a propósito: lee lo que puede. Esta revisión
dice si el archivo es DBML válido, con la línea y la columna del primer error de sintaxis.
"""

import re
from dataclasses import dataclass
from typing import Optional

__all__ = ["DBMLCheck", "check_dbml"]


@dataclass(frozen=True)
class DBMLCheck:
    """Lo que pydbml rechaza de un archivo.

    Attributes:
        message: El motivo, tal como lo da pydbml (en inglés).
        line: Línea del error, si se conoce.
        column: Columna del error, si se conoce.
        syntax: True si es un error de sintaxis; False si el archivo se lee pero algo no
            cuadra (una tabla o columna que no existe, un nombre repetido).
    """

    message: str
    line: Optional[int] = None
    column: Optional[int] = None
    syntax: bool = True


def _line_of(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def check_dbml(text: str) -> Optional[DBMLCheck]:
    """
    Revisa ``text`` con pydbml.

    Args:
        text: Contenido del archivo DBML.

    Returns:
        Optional[DBMLCheck]: El primer problema que encuentra pydbml, o None si el archivo
        es DBML válido. pydbml se detiene en el primero.
    """
    from pydbml import PyDBML
    from pyparsing import ParseBaseException

    try:
        PyDBML(text)
    except ParseBaseException as e:
        message = re.sub(r"\s*\(at char \d+\).*$", "", str(e), flags=re.S)
        return DBMLCheck(message=message, line=e.lineno, column=e.col)
    except SyntaxError as e:
        # pydbml usa SyntaxError para una tabla sin columnas: "... at position N ..."
        position = re.search(r"at position (\d+)", str(e))
        line = _line_of(text, int(position.group(1))) if position else None
        return DBMLCheck(message=str(e), line=line)
    except Exception as e:  # noqa: BLE001 - cualquier otro rechazo de pydbml es un error del archivo
        return DBMLCheck(message=str(e), syntax=False)
    return None
