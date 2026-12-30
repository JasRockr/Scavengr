"""Clasificación de sensibilidad dentro del catálogo (D4).

``extract`` y ``sg.scan`` llenan ``Column.classification`` al extraer, con las reglas
incluidas. Solo usa los nombres de la columna y de la tabla y el tipo: nunca los
datos.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from scavengr.catalog import Catalog, ColumnClassification

if TYPE_CHECKING:
    from scavengr.rules import RuleSet

__all__ = ["classify_catalog"]


def classify_catalog(catalog: Catalog, rules: RuleSet | None = None) -> Catalog:
    """Devuelve una copia del catálogo con la clasificación de cada columna.

    Args:
        catalog: El catálogo; no se modifica.
        rules: Las reglas; por defecto, las de los paquetes incluidos.

    Returns:
        Catalog: El mismo catálogo con ``classification`` en cada columna (se
        recalcula si ya la traía).
    """
    from scavengr.rules import default_rules
    from scavengr.rules.engine import Classifier

    clasificador = Classifier(rules if rules is not None else default_rules())
    tablas = []
    for tabla in catalog.tables:
        nombre = (
            f"{tabla.schema_name}.{tabla.name}" if tabla.schema_name else tabla.name
        )
        columnas = []
        for columna in tabla.columns:
            c = clasificador.classify(columna.name, nombre, columna.type)
            columnas.append(
                columna.model_copy(
                    update={
                        "classification": ColumnClassification(
                            level=c.level,
                            category=c.category,
                            confidence=c.confidence,
                            explanation=c.explanation,
                            sources=list(c.sources),
                            package=c.package,
                            term=c.term or None,
                        )
                    }
                )
            )
        tablas.append(tabla.model_copy(update={"columns": columnas}))
    return catalog.model_copy(update={"tables": tablas})
