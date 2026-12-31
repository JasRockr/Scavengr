"""Del catálogo ``scavengr.catalog/v2`` a las entidades del dominio (PR 1e, A5).

``dictionary`` y ``report`` calculan sobre :class:`~scavengr.core.entities.
DatabaseSchema`. Hasta el PR 1e lo armaba el parser propio desde el DBML; ahora sale
del catálogo, venga del bloque incrustado de un DBML, de pydbml o de un JSON.

Los servicios del diccionario reconocen los tipos por su nombre corto (``varchar``,
no ``character varying``), así que reciben el tipo tal como lo escribe el DBML. El
valor por defecto va con el texto del motor, sin limpiar (decisión del autor, 27 dic
2026): solo el DBML lo limpia, porque no admite los paréntesis extra. Las restricciones
UNIQUE sin índice propio van como índices únicos, para que ninguna salida las pierda.
"""

from __future__ import annotations

import re

from scavengr.catalog import Catalog
from scavengr.catalog import Column as CatalogColumn
from scavengr.catalog import Table as CatalogTable
from scavengr.core.entities import (
    VIEW_NOTE,
    Column,
    DatabaseSchema,
    Index,
    Relationship,
    SampleCounts,
    Table,
)

__all__ = [
    "KIND_NOTES",
    "display_default",
    "display_type",
    "table_note",
    "to_database_schema",
]

KIND_NOTES = {"view": VIEW_NOTE, "partitioned_table": "Tabla particionada"}
"""La nota de las tablas que no son tablas comunes (M2)."""

# Sinónimos de PostgreSQL con espacios y su forma corta; sin parámetros
_SHORT_TYPES = {
    "timestamp without time zone": "timestamp",
    "timestamp with time zone": "timestamptz",
    "character varying": "varchar",
    "double precision": "float8",
}


def display_type(engine_type: str) -> str:
    """El tipo como lo escribe el DBML, sin comillas.

    ``character varying(100)`` → ``varchar(100)``; ``timestamp without time zone``
    → ``timestamp``. Un tipo con espacios que no tiene forma corta queda igual.
    """
    if not engine_type:
        return engine_type
    clean = engine_type.strip()
    lower = clean.lower()
    if " " not in lower:
        return clean
    for original, short in _SHORT_TYPES.items():
        if lower.startswith(original):
            params = re.search(r"\(.*\)$", clean)
            return short + (params.group(0) if params else "")
    return clean


def display_default(default: str | None) -> str | None:
    """El valor por defecto como lo escribe el DBML: en una línea, sin los
    paréntesis externos y, de un ``CREATE DEFAULT … AS valor`` de SQL Server, solo
    el valor. None si no hay o es ``NULL``."""
    if default is None:
        return None
    value = re.sub(r"\s+", " ", default.strip())
    value = re.sub(r"^\((.*)\)$", r"\1", value)
    if "create default" in value.lower():
        match = re.search(r"\bas\s+(.+)$", value, re.IGNORECASE)
        if match:
            value = match.group(1).strip()
    return None if not value or value.upper() == "NULL" else value


def table_note(table: CatalogTable) -> str | None:
    """Qué es la tabla (vista, particionada, partición de…) y su comentario, una
    cosa por línea, como la nota del DBML."""
    notes = [KIND_NOTES[table.kind]] if table.kind in KIND_NOTES else []
    if table.partition_of:
        notes.append(f"Partición de {table.partition_of}")
    if table.comment:
        notes.append(table.comment)
    return "\n".join(notes) or None


def to_database_schema(catalog: Catalog) -> DatabaseSchema:
    """El esquema del dominio de un catálogo.

    Cada tabla se llama ``esquema.tabla``; las FK conservan el orden de sus columnas;
    una tabla es maestra si alguna FK la apunta, como con el parser propio.

    Args:
        catalog: El catálogo.

    Returns:
        DatabaseSchema: Tablas, relaciones e índices; ``name`` es la base, si se
        conoce.
    """
    tables: list[Table] = []
    relationships: list[Relationship] = []
    for source in catalog.tables:
        name = f"{source.schema_name}.{source.name}"
        primary = set(source.primary_key.columns) if source.primary_key else set()
        indexes = [
            Index(
                table=name,
                schema=source.schema_name,
                columns=[e.column or e.expression or "" for e in index.elements],
                expressions=[e.column is None for e in index.elements],
                name=index.name,
                unique=index.unique,
                index_type=index.method.upper() if index.method else None,
                include=list(index.include),
            )
            for index in source.indexes
        ]
        # Una UNIQUE cuyo índice ya está (el motor lo crea con el mismo nombre) no se
        # repite; si no, va como índice único
        names = {index.name for index in indexes if index.name}
        indexes.extend(
            Index(
                table=name,
                schema=source.schema_name,
                columns=list(unique.columns),
                name=unique.name,
                unique=True,
            )
            for unique in source.unique_constraints
            if unique.name is None or unique.name not in names
        )
        tables.append(
            Table(
                name=name,
                schema=source.schema_name,
                note=table_note(source),
                comment=source.comment,
                kind=source.kind,
                columns=[
                    Column(
                        name=column.name,
                        type=display_type(column.type),
                        is_pk=column.name in primary,
                        is_nullable=column.nullable,
                        default=column.default,
                        note=column.comment,
                        sample=_muestra(column),
                    )
                    for column in source.columns
                ],
                indexes=indexes,
            )
        )
        relationships.extend(
            Relationship(
                from_table=name,
                from_column=fk.columns[0],
                to_table=f"{fk.referred_schema}.{fk.referred_table}",
                to_column=fk.referred_columns[0],
                columns=list(fk.columns),
                ref_columns=list(fk.referred_columns),
                constraint_name=fk.name,
            )
            for fk in source.foreign_keys
        )
    referenced = {relationship.to_table for relationship in relationships}
    for table in tables:
        table.is_master = table.name in referenced
    return DatabaseSchema(
        name=catalog.source.database or "Database",
        tables=tables,
        relationships=relationships,
        indexes=[index for table in tables for index in table.indexes],
    )


def _muestra(column: CatalogColumn) -> SampleCounts | None:
    """Los conteos del muestreo que trae el catálogo, para que el diccionario y el
    informe los apliquen igual que extract."""
    clasificacion = column.classification
    if clasificacion is None or clasificacion.evidence is None:
        return None
    evidencia = clasificacion.evidence
    return SampleCounts(
        rows=evidencia.sampled_rows,
        non_null=evidencia.non_null,
        matches=dict(evidencia.pattern_matches),
    )
