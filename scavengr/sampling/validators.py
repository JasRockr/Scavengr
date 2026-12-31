"""Validadores de patrones para el muestreo: dicen si un valor tiene la forma de un
dato sensible, sin guardarlo.

Todos son lineales en el largo del valor (no usan expresiones regulares) y miran como
mucho :data:`MAX_LARGO` caracteres. ``count_matches`` recorre los valores una vez y
devuelve solo conteos: ningún valor sale de aquí.

Fuertes (pueden subir el nivel de una columna):

- ``luhn``: 13 a 19 dígitos (con espacios o guiones) que pasan el algoritmo de Luhn,
  como los números de tarjeta (PCI DSS).
- ``nit``: NIT colombiano con su dígito de verificación, ``900123456-8`` (módulo 11
  de la DIAN). Sin el guion y el dígito no cuenta: uno de cada once números lo
  pasaría por azar.
- ``email``: usuario@dominio.tld.

De apoyo (solo confirman un nombre que ya los sugiere):

- ``cedula``: 6 a 10 dígitos, la forma de una cédula de ciudadanía; no tiene dígito
  de verificación, así que muchos números la tienen.
- ``phone``: 7 a 15 dígitos con ``+``, espacios, guiones, puntos o paréntesis.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

__all__ = [
    "MAX_LARGO",
    "STRONG",
    "SUPPORTING",
    "Counts",
    "count_matches",
    "is_cedula",
    "is_email",
    "is_luhn",
    "is_nit",
    "is_phone",
]

MAX_LARGO = 256
"""Caracteres de cada valor que se miran; la consulta ya los recorta."""

_PESOS_NIT = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)


def _digitos(valor: str, separadores: str) -> str | None:
    """Los dígitos de ``valor`` si solo tiene dígitos y ``separadores``."""
    digitos = []
    for c in valor:
        if c.isdigit() and c.isascii():
            digitos.append(c)
        elif c not in separadores:
            return None
    return "".join(digitos)


def is_luhn(valor: str) -> bool:
    """13 a 19 dígitos que pasan el algoritmo de Luhn."""
    digitos = _digitos(valor.strip(), " -")
    if digitos is None or not 13 <= len(digitos) <= 19 or len(set(digitos)) == 1:
        return False
    total = 0
    for i, d in enumerate(reversed(digitos)):
        n = int(d)
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def is_nit(valor: str) -> bool:
    """``NNNNNNNNN-D``: un NIT con su dígito de verificación (DIAN, módulo 11)."""
    base, guion, dv = valor.strip().replace(".", "").rpartition("-")
    if not guion or len(dv) != 1 or not dv.isdigit() or not 6 <= len(base) <= 15:
        return False
    if not (base.isdigit() and base.isascii()):
        return False
    suma = sum(int(d) * _PESOS_NIT[i] for i, d in enumerate(reversed(base)))
    resto = suma % 11
    return int(dv) == (resto if resto < 2 else 11 - resto)


def is_email(valor: str) -> bool:
    """usuario@dominio.tld, sin espacios y con un dominio que tiene punto."""
    valor = valor.strip()
    if not 6 <= len(valor) <= 254 or valor.count("@") != 1:
        return False
    usuario, dominio = valor.split("@")
    if not usuario or len(usuario) > 64 or any(c.isspace() for c in valor):
        return False
    partes = dominio.split(".")
    if len(partes) < 2 or any(not p for p in partes):
        return False
    return len(partes[-1]) >= 2 and partes[-1].isalpha()


def is_cedula(valor: str) -> bool:
    """6 a 10 dígitos (puntos permitidos): la forma de una cédula colombiana."""
    digitos = _digitos(valor.strip(), ".")
    return digitos is not None and 6 <= len(digitos) <= 10


def is_phone(valor: str) -> bool:
    """7 a 15 dígitos con ``+`` al inicio, espacios, guiones, puntos o paréntesis."""
    valor = valor.strip()
    if valor.startswith("+"):
        valor = valor[1:]
    digitos = _digitos(valor, " -.()")
    return digitos is not None and 7 <= len(digitos) <= 15


STRONG: dict[str, Callable[[str], bool]] = {
    "luhn": is_luhn,
    "nit": is_nit,
    "email": is_email,
}
SUPPORTING: dict[str, Callable[[str], bool]] = {
    "cedula": is_cedula,
    "phone": is_phone,
}
_TODOS = {**STRONG, **SUPPORTING}


@dataclass
class Counts:
    """Cuántos valores se leyeron, cuántos no eran nulos y cuántos pasan cada
    validador. Nunca los valores."""

    rows: int = 0
    non_null: int = 0
    matches: dict[str, int] = field(default_factory=lambda: dict.fromkeys(_TODOS, 0))

    def add(self, valor: object) -> None:
        """Cuenta un valor y lo descarta."""
        self.rows += 1
        if valor is None:
            return
        texto = (valor if isinstance(valor, str) else str(valor))[:MAX_LARGO]
        if not texto.strip():
            return
        self.non_null += 1
        for nombre, valida in _TODOS.items():
            if valida(texto):
                self.matches[nombre] += 1


def count_matches(valores: Iterable[object]) -> Counts:
    """Cuenta los patrones de ``valores``; cada valor se descarta al contarlo."""
    conteo = Counts()
    for valor in valores:
        conteo.add(valor)
    return conteo
