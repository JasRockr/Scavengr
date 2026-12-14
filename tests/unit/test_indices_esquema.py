"""[A2] Índices asociados por (schema, table), nunca solo por el nombre de la tabla."""

from unittest import mock

from scavengr.application import ExtractMetadata
from scavengr.core.entities import Column, DatabaseSchema, Index, Table
from scavengr.infrastructure.database.scanners import MSSQLScanner
from scavengr.infrastructure.formatters import DBMLFormatter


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


def test_extract_guarda_el_esquema_del_indice(tmp_path):
    scanner = mock.MagicMock()
    scanner.get_tables.return_value = []
    scanner.get_columns.return_value = [
        ("public", "clientes", "email", "varchar", None, None, "YES", None),
        ("rrhh", "clientes", "codigo", "int", None, None, "NO", None),
    ]
    scanner.get_primary_keys.return_value = [("rrhh", "clientes", "codigo", 1)]
    scanner.get_foreign_keys.return_value = []
    scanner.get_indexes.return_value = [
        ("public", "clientes", "clientes_email_key", "btree", True, ["email"], [False])
    ]
    scanner.get_visibility_warnings.return_value = []
    scanner.get_security_warnings.return_value = []
    config = {
        "type": "postgresql",
        "host": "h",
        "name": "scv",
        "user": "u",
        "password": "p",
    }
    with (
        mock.patch("scavengr.application.extract.create_connector"),
        mock.patch("scavengr.application.extract.create_scanner", return_value=scanner),
    ):
        use_case = ExtractMetadata(config)
        use_case._connect()
        schema = use_case._normalize_to_domain_entities(
            use_case._extract_raw_metadata()
        )

    (indice,) = schema.indexes
    assert (indice.schema, indice.table, indice.name) == (
        "public",
        "clientes",
        "clientes_email_key",
    )


def test_mssql_no_lista_la_pk_como_indice():
    connector = mock.MagicMock()
    connector.execute_query.return_value = []

    MSSQLScanner(connector).get_indexes()

    query = connector.execute_query.call_args[0][0]
    assert "is_primary_key = 0" in query
