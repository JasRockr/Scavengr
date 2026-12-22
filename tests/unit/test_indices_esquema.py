"""[A2] Índices asociados por (schema, table), nunca solo por el nombre de la tabla."""

from unittest import mock

from scavengr.core.catalog_projection import to_database_schema
from scavengr.core.entities import Column, DatabaseSchema, Index, Table
from scavengr.infrastructure.database.scanners import MSSQLScanner
from scavengr.infrastructure.formatters import DBMLFormatter
from tests.unit.fuente_falsa import catalogo, col, indice, tabla


def _schema(indexes):
    tablas = [
        Table(
            name="clientes",
            schema="public",
            columns=[
                Column(name="id", type="int", is_pk=True),
                Column(name="email", type="varchar"),
            ],
        ),
        Table(
            name="clientes",
            schema="rrhh",
            columns=[Column(name="codigo", type="int", is_pk=True)],
        ),
    ]
    return DatabaseSchema(
        name="scv", tables=tablas, relationships=[], indexes=indexes, metadata={}
    )


def _bloque(dbml, tabla):
    inicio = dbml.index(f"Table {tabla} {{")
    return dbml[inicio : dbml.index("\n}", inicio)]


def test_indice_con_esquema_solo_en_su_tabla():
    indice = Index(
        table="clientes",
        schema="public",
        columns=["email"],
        name="clientes_email_key",
        unique=True,
    )
    dbml = DBMLFormatter(schema=_schema([indice]), metadata={}).format()

    assert "clientes_email_key" in _bloque(dbml, "public.clientes")
    assert "clientes_email_key" not in _bloque(dbml, "rrhh.clientes")


def test_indice_del_parser_con_tabla_completa():
    """El parser guarda la tabla como `schema.tabla` y sin `schema` aparte."""
    indice = Index(table="rrhh.clientes", columns=["codigo"], name="idx_codigo")
    dbml = DBMLFormatter(schema=_schema([indice]), metadata={}).format()

    assert "idx_codigo" in _bloque(dbml, "rrhh.clientes")
    assert "idx_codigo" not in _bloque(dbml, "public.clientes")


def test_extract_guarda_el_esquema_del_indice():
    """El índice de ``public.clientes`` llega al DBML con su esquema, no solo con el
    nombre de la tabla (hay otra ``clientes`` en ``rrhh``)."""
    cat = catalogo(
        tabla(
            "public",
            "clientes",
            [col("email", "varchar")],
            indices=[indice("clientes_email_key", ["email"], unique=True)],
        ),
        tabla(
            "rrhh", "clientes", [col("codigo", "int", nullable=False)], pk=["codigo"]
        ),
    )
    schema = to_database_schema(cat, name="scv")

    (ix,) = schema.indexes
    assert (ix.schema, ix.table, ix.name) == (
        "public",
        "clientes",
        "clientes_email_key",
    )
    dbml = DBMLFormatter(schema=schema, metadata=schema.metadata).format()
    assert "clientes_email_key" in _bloque(dbml, "public.clientes")
    assert "clientes_email_key" not in _bloque(dbml, "rrhh.clientes")


def test_mssql_no_lista_la_pk_como_indice():
    connector = mock.MagicMock()
    connector.execute_query.return_value = []

    MSSQLScanner(connector).get_indexes()

    query = connector.execute_query.call_args[0][0]
    assert "is_primary_key = 0" in query
