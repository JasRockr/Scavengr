"""Clasificación de sensibilidad dentro del catálogo (D4).

``extract`` y ``sg.scan`` llenan ``Column.classification`` al extraer, con las reglas
incluidas. Solo usa los nombres de la columna y de la tabla y el tipo: nunca los
datos.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from scavengr.catalog import Catalog, ColumnClassification, SampleEvidence

if TYPE_CHECKING:
    from scavengr.rules import RuleSet
    from scavengr.sampling import ColumnSample

__all__ = ["classify_catalog"]


def classify_catalog(
    catalog: Catalog,
    rules: RuleSet | None = None,
    samples: Mapping[tuple[str, str, str], ColumnSample] | None = None,
) -> Catalog:
    """Devuelve una copia del catálogo con la clasificación de cada columna.

    Args:
        catalog: El catálogo; no se modifica.
        rules: Las reglas; por defecto, las de los paquetes incluidos.
        samples: Los conteos del muestreo por ``(esquema, tabla, columna)``
            (``scavengr.sampling.sample_catalog``); van en ``evidence`` y pueden
            subir el nivel. Sin ellos, solo los nombres.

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
            muestra = (samples or {}).get((tabla.schema_name, tabla.name, columna.name))
            c = clasificador.classify(columna.name, nombre, columna.type, muestra)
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
                            evidence=_evidencia(muestra),
                        )
                    }
                )
            )
        tablas.append(tabla.model_copy(update={"columns": columnas}))
    return catalog.model_copy(update={"tables": tablas})


def _evidencia(muestra: ColumnSample | None) -> SampleEvidence | None:
    """Los conteos para el catálogo: los validadores que pasó algún valor."""
    if muestra is None:
        return None
    return SampleEvidence(
        sampled_rows=muestra.rows,
        non_null=muestra.non_null,
        pattern_matches={k: v for k, v in muestra.matches.items() if v},
    )
