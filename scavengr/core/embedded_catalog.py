"""El catálogo incrustado al final del DBML (PR 1d2).

El DBML que escribe Scavengr termina con un bloque de comentarios: una marca con el
hash SHA-256 de todo lo anterior, una explicación y el catálogo
``scavengr.catalog/v1`` en JSON comprimido (zlib) y en base64. Así el DBML vuelve al
catálogo sin perder nada de lo que DBML no puede decir (la grafía de los tipos, los
nombres de las restricciones, los avisos), y sin pasar por pydbml.

Si el hash no coincide, alguien editó el DBML después de escribirse: las tablas se
leen del DBML y el bloque solo aporta el origen, los avisos y lo no extraído.

El bloque lleva el catálogo y nada más: sin host, puerto, usuario, contraseña ni
valores de las filas (reglas del catálogo).

El hash detecta ediciones; no es una firma. Quien puede escribir el DBML puede
escribir también el bloque, así que el catálogo merece la misma confianza que el
archivo. Al leer, el bloque se descomprime con un límite (:data:`MAX_BYTES`) y se
valida contra el contrato.
"""

import base64
import binascii
import hashlib
import re
import zlib
from dataclasses import dataclass

from scavengr.catalog import SCHEMA_VERSION, Catalog, InvalidCatalog, parse_catalog

__all__ = ["MARKER", "MAX_BYTES", "Embedded", "embed", "find"]

MARKER = "// scavengr-catalog v1 sha256="
# Un catálogo de 100 000 columnas ocupa unos 12 MB en JSON; el límite deja margen y
# evita que un bloque malicioso agote la memoria al descomprimirse
MAX_BYTES = 256 * 1024 * 1024
_EXPLANATION = (
    f"// Catálogo {SCHEMA_VERSION} de este DBML, comprimido. Scavengr lo lee\n"
    "// sin pérdida mientras el DBML no cambie; si se edita, lee las tablas del\n"
    "// DBML y lo avisa."
)
_LINE = 76
_DATA = re.compile(r"^// ([A-Za-z0-9+/=]+)$")
_HASH = re.compile(r"^[0-9a-f]{64}$")


def _digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def embed(body: str, catalog: Catalog) -> str:
    """El DBML ``body`` con el bloque del catálogo al final.

    Args:
        body: El DBML sin el bloque, con saltos de línea ``\\n``.
        catalog: El catálogo que describe ese DBML.

    Returns:
        str: ``body`` y, tras una línea en blanco, el bloque.
    """
    body = body.rstrip("\n") + "\n\n"
    data = base64.b64encode(
        zlib.compress(catalog.model_dump_json(by_alias=True).encode("utf-8"), 9)
    ).decode("ascii")
    lines = [MARKER + _digest(body), _EXPLANATION]
    lines.extend(f"// {data[i : i + _LINE]}" for i in range(0, len(data), _LINE))
    return body + "\n".join(lines) + "\n"


@dataclass(frozen=True)
class Embedded:
    """Lo que trae el bloque de un DBML.

    Attributes:
        catalog: El catálogo del bloque, o None si no se pudo leer.
        unchanged: True si el DBML es el mismo que se escribió con ese catálogo.
        problem: Por qué no se pudo leer el bloque, o None.
    """

    catalog: Catalog | None
    unchanged: bool
    problem: str | None = None


def _content(data: list[str]) -> bytes | str:
    """El JSON del bloque, o por qué no se puede sacar."""
    if not data:
        return "no trae datos"
    try:
        compressed = base64.b64decode("".join(data), validate=True)
        decompressor = zlib.decompressobj()
        content = decompressor.decompress(compressed, MAX_BYTES)
    except (binascii.Error, zlib.error) as e:
        return str(e)
    if decompressor.unconsumed_tail:
        return f"supera {MAX_BYTES // (1024 * 1024)} MiB al descomprimirse, el límite"
    return content


def find(text: str) -> Embedded | None:
    """Busca el bloque al final de ``text``.

    Args:
        text: El DBML completo, con saltos de línea ``\\n``.

    Returns:
        Embedded | None: Lo que trae el bloque, o None si el DBML no tiene.
    """
    position = text.rfind("\n" + MARKER)
    start = position + 1 if position >= 0 else (0 if text.startswith(MARKER) else -1)
    if start < 0:
        return None
    body = text[:start]
    lines = text[start:].split("\n")
    expected = lines[0][len(MARKER) :]
    data: list[str] = []
    # Después del bloque solo puede haber comentarios: cualquier otra cosa es una
    # edición que el hash no cubre
    edited_after = False
    for line in lines[1:]:
        match = _DATA.match(line)
        if match:
            data.append(match.group(1))
        elif line.strip() and not line.startswith("//"):
            edited_after = True
    unchanged = (
        bool(_HASH.match(expected)) and _digest(body) == expected and not edited_after
    )
    content = _content(data)
    if isinstance(content, str):
        return Embedded(catalog=None, unchanged=False, problem=content)
    try:
        catalog = parse_catalog(content)
    except InvalidCatalog as e:
        return Embedded(catalog=None, unchanged=False, problem=str(e))
    return Embedded(catalog=catalog, unchanged=unchanged)
