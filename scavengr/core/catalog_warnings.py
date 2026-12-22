"""Los avisos del catálogo que no dependen del motor.

Los usan ``extract`` (con los escáneres de la 0.0.5) y la fuente con SQLAlchemy, para
que los dos digan lo mismo con las mismas palabras.
"""

from collections.abc import Iterable, Sequence

from scavengr.catalog import CatalogWarning

# Plural de cada tipo de objeto no extraído, en el orden en que se resumen
UNEXTRACTED_PLURALS = {
    "tabla particionada": "tablas particionadas",
    "tabla foránea": "tablas foráneas",
    "tabla sin columnas": "tablas sin columnas",
    "vista": "vistas",
    "vista materializada": "vistas materializadas",
    "comentario": "comentarios",
    "función": "funciones",
    "procedimiento": "procedimientos",
    "trigger": "triggers",
}


def summarize_unextracted(objects: Iterable[Sequence[str]]) -> str:
    """``1 vista, 2 comentarios``: cuántos objetos hay de cada tipo.

    Args:
        objects: Pares ``(tipo, nombre)``, con el tipo en español y en singular.

    Returns:
        str: El resumen; vacío si no hay objetos.
    """
    counts: dict[str, int] = {}
    for kind, _name in objects:
        counts[kind] = counts.get(kind, 0) + 1
    order = list(UNEXTRACTED_PLURALS) + sorted(set(counts) - set(UNEXTRACTED_PLURALS))
    return ", ".join(
        f"{counts[kind]} "
        f"{kind if counts[kind] == 1 else UNEXTRACTED_PLURALS.get(kind, kind)}"
        for kind in order
        if kind in counts
    )


def no_tables() -> CatalogWarning:
    """Ninguna tabla visible."""
    return CatalogWarning(
        code="no_tables",
        message=(
            "No se encontró ninguna tabla: la base está vacía o el usuario "
            "no tiene permiso para ver sus tablas."
        ),
    )


def no_primary_keys(tables: Sequence[str]) -> CatalogWarning:
    """Ninguna de las tablas tiene una PK visible.

    Args:
        tables: Las tablas, como ``esquema.tabla``.
    """
    n = len(tables)
    sujeto = "La tabla no tiene" if n == 1 else f"Ninguna de las {n} tablas tiene"
    return CatalogWarning(
        code="no_primary_keys",
        message=(
            f"{sujeto} llave primaria visible: puede que el usuario no "
            "tenga permiso para ver las restricciones o que la base no "
            "las defina."
        ),
        objects=list(tables),
    )


def unextracted(objects: Sequence[Sequence[str]]) -> CatalogWarning | None:
    """Lo que la base tiene y esta versión no extrae.

    Args:
        objects: Pares ``(tipo, nombre)``, con el tipo en español y en singular.

    Returns:
        CatalogWarning | None: El aviso, o None si no hay nada sin extraer.
    """
    summary = summarize_unextracted(objects)
    if not summary:
        return None
    return CatalogWarning(
        code="unextracted",
        message=f"La base tiene objetos que esta versión no extrae: {summary}.",
        objects=[name for _kind, name in objects],
    )


def fk_outside_catalog(outside: Sequence[str]) -> CatalogWarning | None:
    """FK desde o hacia tablas que no están en el catálogo.

    Args:
        outside: Cada FK como ``esquema.tabla -> esquema.tabla``.

    Returns:
        CatalogWarning | None: El aviso, o None si todas las FK quedan dentro.
    """
    if not outside:
        return None
    return CatalogWarning(
        code="fk_outside_catalog",
        message=(
            f"{len(outside)} FK desde o hacia tablas que no "
            "están en la extracción (sin permiso para verlas o fuera del "
            f"alcance): {', '.join(outside)}."
        ),
        objects=list(outside),
    )
