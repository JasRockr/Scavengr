"""Escanear una base con SQLAlchemy Inspector y armar su catálogo.

El catálogo sigue el contrato ``scavengr.catalog/v1``. De Inspector sale la
estructura: tablas, vistas, columnas en orden, nulabilidad,
comentarios, PK, FK, UNIQUE e índices. Del motor, con :mod:`.native`, el texto propio
(tipo, valor por defecto y método de índice, F9), las particiones de PostgreSQL (F4),
las UNIQUE de SQL Server (F12) y los avisos que Inspector no da (F3, N15, N26).

Toda tabla se identifica por ``(schema, table)``; una FK con ``referred_schema=None``
apunta al esquema por defecto de la conexión, nunca al de la tabla de origen (F1).
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, cast

from sqlalchemy import Connection, Engine, inspect
from sqlalchemy.engine.interfaces import ReflectedForeignKeyConstraint
from sqlalchemy.engine.reflection import Inspector, ObjectKind
from sqlalchemy.exc import DBAPIError

import scavengr
from scavengr.catalog import (
    UNEXTRACTED_KINDS,
    Catalog,
    CatalogWarning,
    Column,
    ForeignKey,
    Generator,
    Index,
    IndexElement,
    PrimaryKey,
    Source,
    Table,
    Unextracted,
    UniqueConstraint,
)
from scavengr.core import catalog_warnings
from scavengr.infrastructure.source import native
from scavengr.infrastructure.source.engine import (
    READ_ONLY_KEY,
    READ_ONLY_WARNING_KEY,
)
from scavengr.utils.exceptions import (
    ConnectionFailed,
    ProcessingError,
    UnsupportedSource,
)

logger = logging.getLogger(__name__)

EngineType = Literal["postgresql", "mysql", "mssql"]
_ENGINES: dict[str, EngineType] = {
    "postgresql": "postgresql",
    "mysql": "mysql",
    "mariadb": "mysql",
    "mssql": "mssql",
}
_LABELS = {"postgresql": "PostgreSQL", "mysql": "MySQL", "mssql": "SQL Server"}
_SYSTEM_SCHEMAS = {
    "postgresql": {"pg_catalog", "information_schema", "pg_toast"},
    "mssql": {"sys", "INFORMATION_SCHEMA"},
}
# Lo que la 0.0.5 lista como no extraído y ahora va en el catálogo (M2)
_NOW_IN_CATALOG = {"vista", "tabla particionada"}


@dataclass(frozen=True)
class ScanResult:
    """El resultado de :func:`scan`.

    Attributes:
        catalog: Los metadatos, con sus avisos de visibilidad.
        read_only: True si la sesión se abrió en solo lectura (PostgreSQL y
            MySQL/MariaDB); False en SQL Server, que no lo permite, o si falló.
        security_warnings: Riesgos de la conexión, como un usuario que puede escribir
            donde la sesión no se pudo abrir en solo lectura. No van en el catálogo:
            son de quien se conectó, no de la base.
    """

    catalog: Catalog
    read_only: bool
    security_warnings: list[str] = field(default_factory=list)


def _engine_type(engine: Engine) -> EngineType:
    engine_type = _ENGINES.get(engine.dialect.name)
    if engine_type is None:
        raise UnsupportedSource(
            f"Tipo de base de datos no soportado: {engine.dialect.name}"
        )
    return engine_type


def _foreign_key(
    fk: ReflectedForeignKeyConstraint | dict[str, Any], *, default_schema: str
) -> ForeignKey:
    """Una FK de Inspector en el catálogo, con las columnas en el orden de la
    restricción.

    ``referred_schema=None`` es el esquema por defecto de la conexión (F1).
    """
    return ForeignKey(
        name=fk.get("name"),
        columns=list(fk["constrained_columns"]),
        referred_schema=fk.get("referred_schema") or default_schema,
        referred_table=fk["referred_table"],
        referred_columns=list(fk["referred_columns"]),
    )


def _index(ix: dict[str, Any], method: str | None) -> Index | None:
    """Un índice de Inspector en el catálogo; None si un elemento no se pudo leer."""
    names: list[str | None] = list(ix.get("column_names") or [])
    expressions: list[str] = list(ix.get("expressions") or [])
    elements = []
    for position, column in enumerate(names):
        if column is not None:
            elements.append(IndexElement(column=column))
        elif position < len(expressions) and expressions[position]:
            elements.append(IndexElement(expression=expressions[position]))
        else:
            return None
    if not elements:
        return None
    options = ix.get("dialect_options") or {}
    include = options.get("postgresql_include") or options.get("mssql_include") or []
    return Index(
        name=ix.get("name"),
        unique=bool(ix.get("unique")),
        method=method,
        elements=elements,
        include=list(include),
    )


def _schemas(insp: Inspector, engine_type: EngineType) -> list[str | None]:
    """Los esquemas que se escanean; en MySQL, solo la base de la conexión."""
    if engine_type == "mysql":
        return [None]
    system = _SYSTEM_SCHEMAS[engine_type]
    return [
        name
        for name in insp.get_schema_names()
        if name not in system and not name.startswith(("pg_temp_", "pg_toast_temp_"))
    ]


def _comments(insp: Inspector, schema: str | None) -> dict[Any, Any]:
    try:
        return dict(insp.get_multi_table_comment(schema=schema, kind=ObjectKind.ANY))
    except NotImplementedError:
        return {}


def _uniques(insp: Inspector, schema: str | None) -> dict[Any, Any] | None:
    try:
        return dict(insp.get_multi_unique_constraints(schema=schema))
    except NotImplementedError:
        return None  # SQL Server: van por la consulta propia (F12)


def scan(engine: Engine, progress: Callable[[str], None] | None = None) -> ScanResult:
    """Escanea la base del ``engine`` y arma su catálogo.

    Abre una sola conexión (en solo lectura si el motor lo permite, ver
    :func:`create_engine_from_config`) y la cierra al terminar.

    Args:
        engine: El de :func:`create_engine_from_config`.
        progress: Opcional. Se llama con el paso en curso ("Leyendo columnas…") para
            que quien llama lo muestre; la librería no escribe en la consola.

    Returns:
        ScanResult: El catálogo, si la sesión quedó en solo lectura y los avisos de
        seguridad de la conexión.

    Raises:
        ConnectionFailed: Si no se puede conectar.
        ProcessingError: Si el motor rechaza una consulta de metadatos.
        UnsupportedSource: Si el motor no es PostgreSQL, MySQL ni SQL Server.
    """
    engine_type = _engine_type(engine)
    extracted_at = datetime.now(UTC)
    try:
        connection = engine.connect()
    except DBAPIError as e:
        raise ConnectionFailed(
            f"No se pudo conectar a {_LABELS[engine_type]}: {e.orig}"
        ) from e
    try:
        with connection:
            return _scan(
                connection, engine, engine_type, extracted_at, progress or _no_progress
            )
    except DBAPIError as e:
        raise ProcessingError("la extracción", str(e.orig)) from e


def _no_progress(_message: str) -> None:
    """Sin nadie que muestre el paso en curso."""


def _scan(
    connection: Connection,
    engine: Engine,
    engine_type: EngineType,
    extracted_at: datetime,
    step: Callable[[str], None],
) -> ScanResult:
    insp = inspect(connection)
    default_schema = str(insp.default_schema_name or "")
    queries = native.ConnectionQueries(connection)
    scanner = native.scanner_for(engine_type, queries)
    mariadb = bool(getattr(connection.dialect, "is_mariadb", False))
    schemas = _schemas(insp, engine_type)

    # Por fases, como la 0.0.5, para que quien llama vea el mismo progreso
    step("Leyendo columnas…")
    texts = native.column_texts(engine_type, queries, mariadb=mariadb)
    kind = ObjectKind.TABLE | ObjectKind.VIEW
    columns = {s: insp.get_multi_columns(schema=s, kind=kind) for s in schemas}
    views = {s: set(insp.get_view_names(schema=s)) for s in schemas}
    foreign = {
        s: set(getattr(insp, "get_foreign_table_names", lambda **_kw: [])(schema=s))
        for s in schemas
    }
    comments = {s: _comments(insp, s) for s in schemas}
    parents: set[native.Key] = set()
    partition_of: dict[native.Key, str] = {}
    if engine_type == "postgresql":
        parents, partition_of = native.postgresql_partitions(queries)
    step("Leyendo llaves foráneas…")
    fks = {s: insp.get_multi_foreign_keys(schema=s) for s in schemas}
    step("Leyendo llaves primarias…")
    pks = {s: insp.get_multi_pk_constraint(schema=s) for s in schemas}
    uniques = {s: _uniques(insp, s) for s in schemas}
    mssql_uniques = (
        native.mssql_unique_constraints(queries) if engine_type == "mssql" else {}
    )
    step("Leyendo índices…")
    indexes = {s: insp.get_multi_indexes(schema=s) for s in schemas}
    methods = native.index_methods(scanner)

    tables: list[Table] = []
    sqlalchemy_types: list[str] = []
    skipped_indexes: list[str] = []
    for schema in schemas:
        schema_name = schema if schema is not None else default_schema
        for (_schema, name), reflected in columns[schema].items():
            # Tablas foráneas y tablas sin columnas: siguen como no extraídas (N26)
            if name in foreign[schema] or not reflected:
                continue
            key = (schema_name, name)
            catalog_columns = []
            for position, column in enumerate(reflected, start=1):
                text = texts.get((schema_name, name, column["name"]))
                if text is None:
                    sqlalchemy_types.append(f"{schema_name}.{name}.{column['name']}")
                    type_text = str(column["type"].compile(dialect=connection.dialect))
                    default = column.get("default")
                else:
                    type_text, default = text
                catalog_columns.append(
                    Column(
                        name=column["name"],
                        position=position,
                        type=type_text,
                        nullable=bool(column["nullable"]),
                        default=default,
                        comment=column.get("comment"),
                    )
                )
            pk: dict[str, Any] = dict(pks[schema].get((_schema, name)) or {})
            table_indexes = []
            for ix in indexes[schema].get((_schema, name), []):
                index = _index(
                    cast(dict[str, Any], ix),
                    methods.get((schema_name, name, str(ix.get("name")))),
                )
                if index is None:
                    skipped_indexes.append(f"{schema_name}.{name}.{ix.get('name')}")
                else:
                    table_indexes.append(index)
            schema_uniques = uniques[schema]
            if schema_uniques is None:
                table_uniques = [
                    UniqueConstraint(name=uq_name, columns=uq_columns)
                    for uq_name, uq_columns in mssql_uniques.get(key, [])
                ]
            else:
                table_uniques = [
                    UniqueConstraint(name=uq.get("name"), columns=uq["column_names"])
                    for uq in schema_uniques.get((_schema, name), [])
                ]
            if name in views[schema]:
                table_kind: Any = "view"
            elif key in parents:
                table_kind = "partitioned_table"
            elif key in partition_of:
                table_kind = "partition"
            else:
                table_kind = "table"
            tables.append(
                Table(
                    schema_name=schema_name,
                    name=name,
                    kind=table_kind,
                    partition_of=partition_of.get(key),
                    comment=(comments[schema].get((_schema, name)) or {}).get("text"),
                    columns=catalog_columns,
                    primary_key=(
                        PrimaryKey(
                            name=pk.get("name"),
                            columns=pk["constrained_columns"],
                        )
                        if pk.get("constrained_columns")
                        else None
                    ),
                    foreign_keys=[
                        _foreign_key(fk, default_schema=default_schema)
                        for fk in fks[schema].get((_schema, name), [])
                    ],
                    unique_constraints=table_uniques,
                    indexes=table_indexes,
                )
            )
    tables.sort(key=lambda t: (t.schema_name, t.name))

    step("Buscando lo que esta versión no extrae…")
    unextracted = _unextracted(scanner.get_unextracted_objects(), tables)
    warnings = _warnings(
        tables,
        scanner.get_visibility_issues(),
        unextracted,
        sqlalchemy_types,
        skipped_indexes,
    )
    security: list[str] = []
    if connection.info.get(READ_ONLY_WARNING_KEY):
        security.append(str(connection.info[READ_ONLY_WARNING_KEY]))
    security.extend(scanner.get_security_warnings())
    version = connection.dialect.server_version_info
    catalog = Catalog(
        generator=Generator(version=scavengr.__version__),
        source=Source(
            engine=engine_type,
            database=str(engine.url.database or default_schema),
            server_version=".".join(str(part) for part in version) if version else None,
        ),
        extracted_at=extracted_at,
        tables=tables,
        unextracted=catalog_unextracted(unextracted),
        warnings=warnings,
    )
    logger.debug(
        "Catálogo de %s: %d tablas, %d avisos",
        engine_type,
        len(tables),
        len(warnings),
    )
    return ScanResult(
        catalog=catalog,
        read_only=connection.info.get(READ_ONLY_KEY) is True,
        security_warnings=security,
    )


def catalog_unextracted(objects: Sequence[Sequence[str]]) -> list[Unextracted]:
    """Los pares ``(etiqueta, nombre)`` de los escáneres, con su código estable.

    Una etiqueta sin código (de una versión más nueva del escáner, por ejemplo) va
    como ``other``: no se pierde.
    """
    return [
        Unextracted(kind=UNEXTRACTED_KINDS.get(str(label), "other"), name=str(name))
        for label, name in objects
    ]


def _unextracted(
    objects: Sequence[Sequence[str]], tables: Sequence[Table]
) -> list[tuple[str, str]]:
    """Lo que la 0.0.5 lista como no extraído, sin lo que ya está en el catálogo.

    Una vista, una tabla particionada o un comentario salen de la lista solo si el
    catálogo los tiene; si no, siguen avisados.
    """
    in_catalog = {f"{t.schema_name}.{t.name}" for t in tables}
    commented = {f"{t.schema_name}.{t.name}" for t in tables if t.comment} | {
        f"{t.schema_name}.{t.name}.{c.name}"
        for t in tables
        for c in t.columns
        if c.comment
    }
    result = []
    for label, name in objects:
        if label in _NOW_IN_CATALOG and name in in_catalog:
            continue
        if label == "comentario" and name in commented:
            continue
        result.append((str(label), str(name)))
    return result


def _warnings(
    tables: Sequence[Table],
    scanner_issues: Sequence[CatalogWarning],
    unextracted: Sequence[tuple[str, str]],
    sqlalchemy_types: Sequence[str],
    skipped_indexes: Sequence[str],
) -> list[CatalogWarning]:
    """Los avisos del catálogo, en el mismo orden que los de ``extract``."""
    warnings: list[CatalogWarning] = []
    base = [t for t in tables if t.kind in ("table", "partition")]
    if not base:
        warnings.append(catalog_warnings.no_tables())
    elif not any(t.primary_key for t in base):
        warnings.append(
            catalog_warnings.no_primary_keys(
                [f"{t.schema_name}.{t.name}" for t in base]
            )
        )
    warnings.extend(scanner_issues)
    if sqlalchemy_types:
        warnings.append(
            CatalogWarning(
                code="limited_visibility",
                message=(
                    f"No se pudo leer el tipo propio del motor de "
                    f"{len(sqlalchemy_types)} columnas: van con el tipo de "
                    "SQLAlchemy y su valor por defecto puede venir reescrito."
                ),
                objects=list(sqlalchemy_types),
            )
        )
    if skipped_indexes:
        warnings.append(
            CatalogWarning(
                code="limited_visibility",
                message=(
                    f"No se pudieron leer los elementos de {len(skipped_indexes)} "
                    "índices: no van en el catálogo."
                ),
                objects=list(skipped_indexes),
            )
        )
    keys = {(t.schema_name, t.name) for t in tables}
    outside = [
        f"{t.schema_name}.{t.name} -> {fk.referred_schema}.{fk.referred_table}"
        for t in tables
        for fk in t.foreign_keys
        if (fk.referred_schema, fk.referred_table) not in keys
    ]
    for warning in (
        catalog_warnings.unextracted(unextracted),
        catalog_warnings.fk_outside_catalog(outside),
    ):
        if warning:
            warnings.append(warning)
    return warnings
