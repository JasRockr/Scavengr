"""La entrada de ``dictionary``, ``report`` y ``validate``: el catálogo (PR 1e, A5).

``-i`` acepta un DBML o el JSON del catálogo; el formato sale de la extensión (D5).
De un DBML, el catálogo sale del bloque incrustado o, si el DBML se editó o no lo
escribió Scavengr, de pydbml. El parser propio ya no interviene.
"""

from __future__ import annotations

from scavengr.catalog import Catalog, read_catalog_file
from scavengr.core.catalog_entities import to_database_schema
from scavengr.core.entities import DatabaseSchema
from scavengr.infrastructure.parsers.dbml_reader import is_origin_note, read_dbml_file
from scavengr.utils.validators import CATALOG_EXTENSION, is_catalog_path

__all__ = [
    "CATALOG_EXTENSION",
    "is_catalog_path",
    "load_catalog",
    "output_warnings",
    "read_schema",
]

# Avisos que no cambian el diccionario ni el informe: lo no extraído ya lo avisa
# extract, y las estadísticas todavía no se usan (Fase 2)
_NOT_ABOUT_OUTPUT = {"unextracted", "hidden_statistics"}


def load_catalog(path: str) -> Catalog:
    """El catálogo de un archivo: JSON si termina en ``.json``; si no, DBML.

    Raises:
        FileNotFoundError: Si el archivo no existe.
        InputTooLarge: Si pesa más que el límite.
        InvalidCatalog: Si el JSON no cumple ``scavengr.catalog/v2``.
        InvalidDBML: Si el DBML no es válido (con línea y columna).
    """
    if is_catalog_path(path):
        return read_catalog_file(path)
    return read_dbml_file(path)


def output_warnings(catalog: Catalog) -> list[str]:
    """Los avisos del catálogo que afectan al diccionario y al informe.

    Repite la visibilidad incompleta (valores por defecto ocultos, PK que no se ven,
    FK fuera del catálogo…) y lo que se perdió al leer el DBML (editado, con
    elementos que el catálogo no representa, bloque dañado). No repite lo no
    extraído, que ya avisa ``extract``, ni la nota de que un DBML externo no trae
    motor, base ni fecha (decisión del autor, 26 dic 2026).
    """
    return [
        warning.message
        for warning in catalog.warnings
        if warning.code not in _NOT_ABOUT_OUTPUT and not is_origin_note(warning)
    ]


def read_schema(source: str | Catalog) -> tuple[DatabaseSchema, list[str]]:
    """El esquema del dominio y los avisos de la salida, de una ruta o de un
    catálogo ya leído.

    Raises:
        Lo mismo que :func:`load_catalog`, si ``source`` es una ruta.
    """
    catalog = source if isinstance(source, Catalog) else load_catalog(source)
    return to_database_schema(catalog), output_warnings(catalog)
