"""Escribir el catálogo: DBML o JSON (``extract`` y ``sg.export``).

El JSON es el catálogo tal cual, sin nada fuera. El DBML lleva el catálogo incrustado
al final; lo que DBML no puede escribir va comentado y se devuelve en ``warnings``.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from scavengr.catalog import Catalog
from scavengr.utils.validators import is_catalog_path

__all__ = ["ExportResult", "export_catalog"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExportResult:
    """Lo que escribió :func:`export_catalog`.

    Attributes:
        path: El archivo escrito.
        format: ``dbml`` o ``json``.
        file_size: Su tamaño en bytes.
        tables: Tablas escritas. En DBML, las que tienen columnas visibles (las
            demás van comentadas); en JSON, todas.
        columns: Columnas de esas tablas.
        relationships: Llaves foráneas del catálogo, también las que el DBML deja
            comentadas.
        indexes: Índices de esas tablas.
        warnings: Lo que el DBML no pudo escribir tal cual y dejó comentado. Vacío en
            JSON: el catálogo va entero.
    """

    path: Path
    format: str
    file_size: int
    tables: int
    columns: int
    relationships: int
    indexes: int
    warnings: list[str] = field(default_factory=list)


def export_catalog(
    catalog: Catalog,
    path: str | os.PathLike[str],
    *,
    project_name: str,
    generated_at: datetime | None = None,
) -> ExportResult:
    """Escribe el catálogo en ``path``: JSON si termina en ``.json``; si no, DBML.

    Crea la carpeta si no existe. El JSON va legible (sangría de 2), en UTF-8 y con
    fin de línea ``\\n``.

    Args:
        catalog: El catálogo.
        path: El archivo de salida.
        project_name: Nombre del bloque ``Project`` del DBML.
        generated_at: Fecha de la cabecera del DBML; por defecto, ahora.

    Returns:
        ExportResult: Qué se escribió y lo que el DBML dejó comentado.

    Raises:
        OSError: Si no se puede escribir.
    """
    target = Path(path)
    if target.parent and not target.parent.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
    if is_catalog_path(str(target)):
        with open(target, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(catalog.to_json())
        logger.info(f"Catálogo guardado: {target}")
        return ExportResult(
            path=target,
            format="json",
            file_size=target.stat().st_size,
            tables=len(catalog.tables),
            columns=sum(len(table.columns) for table in catalog.tables),
            relationships=sum(len(table.foreign_keys) for table in catalog.tables),
            indexes=sum(len(table.indexes) for table in catalog.tables),
        )

    from scavengr.infrastructure.formatters import DBMLFormatter

    formatter = DBMLFormatter(
        catalog,
        project_name=project_name,
        generated_at=generated_at or datetime.now(),
    )
    formatter.save_to_file(str(target))
    logger.info(f"Archivo DBML guardado: {target}")
    counts = formatter.counts
    return ExportResult(
        path=target,
        format="dbml",
        file_size=target.stat().st_size,
        tables=counts.tables,
        columns=counts.columns,
        relationships=counts.relationships,
        indexes=counts.indexes,
        warnings=list(formatter.gaps),
    )
