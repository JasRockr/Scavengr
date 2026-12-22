"""Del catálogo ``scavengr.catalog/v1`` al esquema del que se escribe el DBML.

Hasta que el DBML se escriba con pydbml (PR 1d), ``extract`` saca el DBML de la 0.0.5
a partir del catálogo. El DBML no tiene lugar para vistas, tablas particionadas
padre ni comentarios: van, como en la 0.0.5, en la lista de objetos que esta
versión no extrae, al inicio del archivo. El catálogo sí los trae.
"""

from scavengr.catalog import UNEXTRACTED_KINDS, Catalog, CatalogWarning
from scavengr.core.entities import Column, DatabaseSchema, Index, Relationship, Table

# Clases de tabla del catálogo que el DBML de la 0.0.5 escribe como tablas
_DBML_KINDS = ("table", "partition")
# Lo que el DBML de la 0.0.5 lista como no extraído aunque el catálogo lo tenga
_KIND_LABELS = {"view": "vista", "partitioned_table": "tabla particionada"}
_CODE_LABELS = {code: label for label, code in UNEXTRACTED_KINDS.items()}
# Avisos del catálogo que el DBML dice a su manera (lista de no extraídos) o que
# el formatter escribe junto a cada FK
_NOT_IN_DBML_HEADER = ("unextracted", "fk_outside_catalog")


def dbml_unextracted(catalog: Catalog) -> list[tuple[str, str]]:
    """Lo que el DBML lista como no extraído, en pares ``(tipo, nombre)``.

    Las vistas, las tablas particionadas padre y los comentarios del catálogo, más
    lo que el catálogo tampoco extrae, ordenado por tipo y nombre como en la 0.0.5.

    Args:
        catalog: El catálogo de la base.

    Returns:
        list[tuple[str, str]]: Pares con el tipo en español y en singular.
    """
    objects: list[tuple[str, str]] = []
    for table in catalog.tables:
        full_name = f"{table.schema_name}.{table.name}"
        if table.kind in _KIND_LABELS:
            objects.append((_KIND_LABELS[table.kind], full_name))
        if table.comment:
            objects.append(("comentario", full_name))
        objects.extend(
            ("comentario", f"{full_name}.{column.name}")
            for column in table.columns
            if column.comment
        )
    objects.extend(
        (_CODE_LABELS.get(item.kind, "otro objeto"), item.name)
        for item in catalog.unextracted
    )
    return sorted(objects)


def dbml_warnings(catalog: Catalog) -> list[CatalogWarning]:
    """Los avisos de visibilidad que van comentados al inicio del DBML (N30).

    Args:
        catalog: El catálogo de la base.

    Returns:
        list[CatalogWarning]: Los del catálogo, sin los de objetos no extraídos ni
        los de FK hacia fuera, que el DBML dice de otra forma.
    """
    return [w for w in catalog.warnings if w.code not in _NOT_IN_DBML_HEADER]


def to_database_schema(catalog: Catalog, name: str) -> DatabaseSchema:
    """El esquema del que el formatter escribe el DBML de la 0.0.5.

    Las tablas se identifican por ``(schema, table)``; las FK conservan el orden de
    sus columnas. ``metadata`` trae ``unextracted`` (ver :func:`dbml_unextracted`) y
    ``orphan_primary_keys``: las columnas de una PK que la tabla no muestra (N20).

    Args:
        catalog: El catálogo de la base.
        name: Nombre de la base, para el encabezado del DBML.

    Returns:
        DatabaseSchema: Tablas, relaciones e índices de lo que el DBML escribe.
    """
    tables: list[Table] = []
    indexes: list[Index] = []
    orphan_primary_keys: dict[str, list[str]] = {}
    for table in catalog.tables:
        if table.kind not in _DBML_KINDS:
            continue
        pk = table.primary_key.columns if table.primary_key else []
        names = {column.name for column in table.columns}
        orphans = [column for column in pk if column not in names]
        if orphans:
            orphan_primary_keys[f"{table.schema_name}.{table.name}"] = orphans
        tables.append(
            Table(
                name=table.name,
                schema=table.schema_name,
                columns=[
                    Column(
                        name=column.name,
                        type=column.type,
                        is_pk=column.name in pk,
                        is_nullable=column.nullable,
                        default=column.default,
                    )
                    for column in table.columns
                ],
            )
        )
        indexes.extend(
            Index(
                schema=table.schema_name,
                table=table.name,
                name=index.name,
                index_type=index.method,
                unique=index.unique,
                columns=[
                    element.column
                    if element.column is not None
                    else str(element.expression)
                    for element in index.elements
                ],
                expressions=[
                    element.expression is not None for element in index.elements
                ],
            )
            for index in table.indexes
        )

    # Todas las FK del catálogo, también las de tablas que el DBML no escribe: el
    # formatter comenta las que no puede representar y lo avisa (N19)
    relationships = [
        Relationship(
            from_table=f"{table.schema_name}.{table.name}",
            from_column=fk.columns[0],
            to_table=f"{fk.referred_schema}.{fk.referred_table}",
            to_column=fk.referred_columns[0],
            columns=list(fk.columns),
            ref_columns=list(fk.referred_columns),
            constraint_name=fk.name,
        )
        for table in catalog.tables
        for fk in table.foreign_keys
    ]
    return DatabaseSchema(
        name=name,
        tables=tables,
        relationships=relationships,
        indexes=indexes,
        metadata={
            "unextracted": dbml_unextracted(catalog),
            "orphan_primary_keys": orphan_primary_keys,
        },
    )
