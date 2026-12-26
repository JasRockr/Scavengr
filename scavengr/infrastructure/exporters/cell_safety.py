"""Celdas seguras en Excel y CSV (N34).

Los nombres, tipos y comentarios que llegan al diccionario y al informe vienen de la
base o de un DBML, y los puede escribir alguien más. Una hoja de cálculo ejecuta como
fórmula el texto que empieza con ``=`` (y en CSV también con ``+``, ``-``, ``@``,
tabulador o retorno): ``=HYPERLINK(…)`` o ``=cmd|…`` en un comentario terminaría
vivo en el archivo de quien lo abre.

- Excel: openpyxl guarda como fórmula el texto que empieza con ``=``; aquí vuelve a
  ser texto. Se ve igual, pero Excel no lo ejecuta.
- CSV: el formato no distingue texto de fórmula; se antepone un apóstrofo, como
  recomienda OWASP.
- Excel no admite algunos caracteres de control: antes rompían la exportación entera;
  ahora se escriben visibles, como ``\\x07``.

Todo cambio se cuenta y se devuelve como aviso: nada se transforma en silencio.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from typing import Any

__all__ = ["CSV_FORMULA_START", "CellGuard", "column_places"]

CSV_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
"""Con qué no puede empezar una celda de CSV (OWASP, CSV Injection)."""

# Los que openpyxl rechaza (IllegalCharacterError): todos los de control menos
# tabulador, salto de línea y retorno
_EXCEL_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _plural(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _places(counter: Counter[str], kind: str) -> str:
    return f"{kind} {', '.join(counter)}"


class CellGuard:
    """Neutraliza las celdas de una exportación y cuenta lo que cambió.

    Args:
        places: Cómo se nombra dónde está cada celda en los avisos (``"columnas"``,
            ``"hojas"``).
    """

    def __init__(self, places: str = "columnas") -> None:
        self.places = places
        self._formulas: Counter[str] = Counter()
        self._apostrophes: Counter[str] = Counter()
        self._controls: Counter[str] = Counter()

    def excel(self, value: Any, place: str) -> Any:
        """El valor listo para asignarlo a una celda de openpyxl."""
        if not isinstance(value, str) or not _EXCEL_ILLEGAL.search(value):
            return value
        self._controls[place] += 1
        return _EXCEL_ILLEGAL.sub(lambda m: f"\\x{ord(m.group()):02x}", value)

    def excel_tree(self, value: Any, place: str) -> Any:
        """Como :meth:`excel`, para dicts y listas anidados (los datos del
        informe)."""
        if isinstance(value, dict):
            return {k: self.excel_tree(v, place) for k, v in value.items()}
        if isinstance(value, list):
            return [self.excel_tree(v, place) for v in value]
        return self.excel(value, place)

    def workbook(self, book: Any, place_of: Any = None) -> None:
        """Vuelve texto toda celda que openpyxl guardaría como fórmula.

        Args:
            book: El ``Workbook`` de openpyxl, ya lleno.
            place_of: Función ``(hoja, celda) -> str`` que nombra dónde está la
                celda en el aviso; por defecto, el título de la hoja.
        """
        for sheet in book.worksheets:
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.data_type == "f":
                        cell.data_type = "s"
                        place = place_of(sheet, cell) if place_of else sheet.title
                        self._formulas[place] += 1

    def csv(self, value: Any, place: str) -> Any:
        """El valor listo para una celda de CSV."""
        if isinstance(value, str) and value.startswith(CSV_FORMULA_START):
            self._apostrophes[place] += 1
            return "'" + value
        return value

    def warnings(self) -> list[str]:
        """Lo que cambió, para los avisos del resultado."""
        found: list[str] = []
        if self._formulas:
            count = sum(self._formulas.values())
            found.append(
                f"{_plural(count, 'celda empieza', 'celdas empiezan')} con «=» y "
                f"{'va' if count == 1 else 'van'} como texto, no como fórmula, para "
                f"que Excel no {'la' if count == 1 else 'las'} ejecute "
                f"({_places(self._formulas, self.places)})."
            )
        if self._apostrophes:
            count = sum(self._apostrophes.values())
            found.append(
                f"{_plural(count, 'celda empieza', 'celdas empiezan')} con =, +, -, @, "
                f"tabulador o retorno: {'va' if count == 1 else 'van'} con un "
                "apóstrofo delante para que una hoja de cálculo no "
                f"{'la' if count == 1 else 'las'} ejecute como fórmula "
                f"({_places(self._apostrophes, self.places)})."
            )
        if self._controls:
            count = sum(self._controls.values())
            found.append(
                f"{_plural(count, 'celda traía', 'celdas traían')} caracteres de "
                "control que Excel no admite: van escritos como \\xNN "
                f"({_places(self._controls, self.places)})."
            )
        return found


def column_places(headers: Iterable[str]) -> Any:
    """``place_of`` para :meth:`CellGuard.workbook` con los encabezados de la
    primera fila."""
    names = list(headers)

    def place_of(_sheet: Any, cell: Any) -> str:
        return names[cell.column - 1] if cell.row > 1 else "encabezado"

    return place_of
