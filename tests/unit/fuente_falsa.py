"""Catálogos de prueba y una fuente falsa para ``extract`` sin base de datos.

``extract`` lee la base con :func:`scavengr.infrastructure.source.scan`. Aquí se
reemplaza por una que devuelve un catálogo armado a mano, con los avisos que
calcularía la fuente real (``inspector._warnings``).
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest import mock

from scavengr.catalog import (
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
    UniqueConstraint,
)
from scavengr.infrastructure.source import ScanResult
from scavengr.infrastructure.source import inspector as inspector_mod

FECHA = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def col(nombre, tipo="integer", *, nullable=True, default=None, comment=None):
    """Una columna; la posición la pone :func:`tabla`."""
    return (nombre, tipo, nullable, default, comment)


def fk(columnas, ref_esquema, ref_tabla, ref_columnas, nombre=None):
    return ForeignKey(
        name=nombre,
        columns=list(columnas),
        referred_schema=ref_esquema,
        referred_table=ref_tabla,
        referred_columns=list(ref_columnas),
    )


def indice(nombre, elementos, *, unique=False, method=None):
    """``elementos``: nombres de columna o ``("expr", "lower(email)")``."""
    return Index(
        name=nombre,
        unique=unique,
        method=method,
        elements=[
            IndexElement(expression=e[1])
            if isinstance(e, tuple)
            else IndexElement(column=e)
            for e in elementos
        ],
    )


def tabla(
    esquema,
    nombre,
    columnas,
    *,
    pk=None,
    pk_nombre=None,
    fks=(),
    indices=(),
    kind="table",
    comment=None,
    partition_of=None,
    unicos=(),
):
    """``unicos``: pares ``(nombre, [columnas])`` de restricciones UNIQUE."""
    return Table(
        schema_name=esquema,
        name=nombre,
        kind=kind,
        partition_of=partition_of,
        comment=comment,
        columns=[
            Column(
                name=c[0],
                position=posicion,
                type=c[1],
                nullable=c[2],
                default=c[3],
                comment=c[4],
            )
            for posicion, c in enumerate(columnas, start=1)
        ],
        primary_key=PrimaryKey(name=pk_nombre, columns=list(pk)) if pk else None,
        foreign_keys=list(fks),
        unique_constraints=[
            UniqueConstraint(name=nombre_uq, columns=list(columnas_uq))
            for nombre_uq, columnas_uq in unicos
        ],
        indexes=list(indices),
    )


def catalogo(
    *tablas: Table,
    motor: str = "postgresql",
    base: str = "scv",
    no_extraidos: Sequence[tuple[str, str]] = (),
    avisos: Sequence[CatalogWarning] = (),
) -> Catalog:
    """Un catálogo con los avisos que daría la fuente real.

    Args:
        tablas: Las tablas, ya en el orden (schema, name) de la fuente.
        motor: ``postgresql``, ``mysql`` o ``mssql``.
        base: Nombre de la base.
        no_extraidos: Pares ``(etiqueta, nombre)`` como los de los escáneres
            (``("trigger", "public.t.tg")``).
        avisos: Avisos de visibilidad del escáner (``hidden_defaults``…).
    """
    return Catalog(
        generator=Generator(version="0.0.0-test"),
        source=Source(engine=motor, database=base),
        extracted_at=FECHA,
        tables=list(tablas),
        unextracted=inspector_mod.catalog_unextracted(no_extraidos),
        warnings=inspector_mod._warnings(
            list(tablas), list(avisos), list(no_extraidos), [], []
        ),
    )


@contextmanager
def fuente(cat=None, *, read_only=True, seguridad=(), error=None) -> Iterator[dict]:
    """Reemplaza la fuente de ``extract``: ``scan`` devuelve ``cat`` (o lanza
    ``error``).

    Devuelve un diccionario con ``engine`` (el Engine falso), ``scan`` (el mock) y
    ``config`` (con qué se creó el Engine).
    """
    engine = mock.MagicMock(name="engine")
    llamadas: dict = {"engine": engine}

    def crear(config):
        llamadas["config"] = config
        return engine

    with (
        mock.patch(
            "scavengr.application.extract.create_engine_from_config",
            side_effect=crear,
        ),
        mock.patch("scavengr.application.extract.scan") as scan,
    ):
        if error is not None:
            scan.side_effect = error
        else:
            scan.return_value = ScanResult(
                catalog=cat if cat is not None else catalogo(),
                read_only=read_only,
                security_warnings=list(seguridad),
            )
        llamadas["scan"] = scan
        yield llamadas


def formateador(schema, metadata=None, *, motor=None):
    """El ``DBMLFormatter`` de un ``DatabaseSchema`` de prueba, pasado a catálogo.

    Las pruebas del DBML se escribieron con las entidades de la 0.0.5; esto las pasa
    al catálogo del que ahora escribe el formatter. Una tabla sin esquema va en
    ``public``; un índice de una tabla que no está, en una tabla sin columnas. De
    ``metadata`` se usan el nombre del sistema, el motor, la base, los avisos de
    visibilidad, los objetos no extraídos y la fecha (``extraction_date``).
    """
    from scavengr.infrastructure.formatters import DBMLFormatter

    metadata = metadata or {}
    info = metadata.get("database_info", {})
    nombre = (lambda t: f"{t.schema or 'public'}.{t.name}") if schema else None
    tablas = {}
    for t in schema.tables if schema else []:
        tablas[nombre(t)] = {
            "schema_name": t.schema or "public",
            "name": t.name,
            "columns": [
                Column(
                    name=c.name,
                    position=posicion,
                    type=c.type,
                    nullable=c.is_nullable,
                    default=c.default,
                    comment=c.note,
                )
                for posicion, c in enumerate(t.columns, start=1)
            ],
            "pk": [c.name for c in t.columns if c.is_pk],
            "foreign_keys": [],
            "indexes": [],
        }

    def _tabla(completo):
        if completo not in tablas:
            esquema, _, nombre_tabla = completo.partition(".")
            tablas[completo] = {
                "schema_name": esquema if nombre_tabla else "public",
                "name": nombre_tabla or esquema,
                "columns": [],
                "pk": [],
                "foreign_keys": [],
                "indexes": [],
            }
        return tablas[completo]

    def _completo(nombre_tabla):
        return nombre_tabla if "." in nombre_tabla else f"public.{nombre_tabla}"

    for r in schema.relationships if schema else []:
        esquema, _, destino = _completo(r.to_table).partition(".")
        _tabla(_completo(r.from_table))["foreign_keys"].append(
            ForeignKey(
                name=r.constraint_name,
                columns=list(r.columns or [r.from_column]),
                referred_schema=esquema,
                referred_table=destino,
                referred_columns=list(r.ref_columns or [r.to_column]),
            )
        )
    for ix in schema.indexes if schema else []:
        _tabla(_completo(ix.full_table))["indexes"].append(
            Index(
                name=ix.name,
                unique=ix.unique,
                method=ix.index_type,
                elements=[
                    IndexElement(expression=c) if es_expr else IndexElement(column=c)
                    for c, es_expr in zip(ix.columns, ix.expressions, strict=True)
                ],
            )
        )
    for completo, columnas in (metadata.get("orphan_primary_keys") or {}).items():
        _tabla(_completo(completo))["pk"].extend(columnas)
    cat = Catalog(
        generator=Generator(version="0.0.0-test"),
        source=Source(
            engine=motor or info.get("type", "postgresql"),
            database=info.get("database", "Unknown"),
        ),
        extracted_at=FECHA,
        tables=[
            Table(
                schema_name=d["schema_name"],
                name=d["name"],
                kind="table",
                columns=d["columns"],
                primary_key=PrimaryKey(columns=d["pk"]) if d["pk"] else None,
                foreign_keys=d["foreign_keys"],
                indexes=d["indexes"],
            )
            for d in tablas.values()
        ],
        unextracted=inspector_mod.catalog_unextracted(
            metadata.get("unextracted") or []
        ),
        warnings=[
            CatalogWarning(code="limited_visibility", message=str(w))
            for w in metadata.get("visibility_warnings") or []
        ],
    )
    fecha = metadata.get("extraction_date")
    return DBMLFormatter(
        cat,
        project_name=metadata.get("source_system", {}).get("name", "Unknown"),
        generated_at=datetime.fromisoformat(fecha) if fecha else None,
    )
