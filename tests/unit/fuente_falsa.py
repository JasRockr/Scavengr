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
):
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
