"""[A3][N18] Índices por expresión, columnas en orden, `unique` fiel y tipos completos.

Los tres escáneres devuelven los índices con la misma forma:
(schema, table, name, type, is_unique, columns, is_expression), con las columnas (o
expresiones) en el orden del índice.
"""

from unittest import mock

from scavengr.core.entities import Column, DatabaseSchema, Index, Table
from scavengr.infrastructure.database.scanners import (
    MSSQLScanner,
    MySQLScanner,
    PostgreSQLScanner,
)
from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.infrastructure.parsers import DBMLParser


def _connector(*respuestas):
    connector = mock.MagicMock()
    connector.execute_query.side_effect = list(respuestas)
    return connector


class TestEscaneres:
    def test_postgresql_expresion_y_columnas(self):
        filas = [
            (
                "ventas",
                "pedidos",
                "idx_ped_lower",
                "btree",
                False,
                ["lower(estado::text)"],
                [True],
            ),
            (
                "public",
                "clientes",
                "idx_nombre",
                "btree",
                True,
                ["NombreCompleto", "email"],
                [False, False],
            ),
        ]
        scanner = PostgreSQLScanner(_connector(filas))

        indices = scanner.get_indexes()

        query = scanner.connector.execute_query.call_args[0][0]
        assert "pg_get_indexdef" in query
        assert indices == [
            (
                "ventas",
                "pedidos",
                "idx_ped_lower",
                "btree",
                False,
                ["lower(estado::text)"],
                [True],
            ),
            (
                "public",
                "clientes",
                "idx_nombre",
                "btree",
                True,
                ["NombreCompleto", "email"],
                [False, False],
            ),
        ]

    def test_mysql_columnas_en_orden_y_unique_real(self):
        tiene_expression = [(0,)]  # MariaDB: STATISTICS no tiene EXPRESSION
        filas = [
            ("scv", "pedidos", "idx_cli_estado", "BTREE", 1, 1, "cliente_id", None),
            ("scv", "pedidos", "idx_cli_estado", "BTREE", 1, 2, "estado", None),
            ("scv", "clientes", "email", "BTREE", 0, 1, "email", None),
        ]
        indices = MySQLScanner(_connector(tiene_expression, filas)).get_indexes()

        assert indices == [
            (
                "scv",
                "pedidos",
                "idx_cli_estado",
                "btree",
                False,
                ["cliente_id", "estado"],
                [False, False],
            ),
            ("scv", "clientes", "email", "btree", True, ["email"], [False]),
        ]

    def test_mysql_8_indice_funcional(self):
        tiene_expression = [(1,)]
        filas = [("scv", "t", "idx_f", "BTREE", 1, 1, None, "lower(`nombre`)")]
        connector = _connector(tiene_expression, filas)

        (indice,) = MySQLScanner(connector).get_indexes()

        assert "EXPRESSION" in connector.execute_query.call_args[0][0]
        assert indice[5:] == (["lower(`nombre`)"], [True])

    def test_mssql_sin_columnas_incluidas(self):
        filas = [
            (
                "ventas",
                "pedidos",
                "idx_ped_estado",
                "NONCLUSTERED",
                False,
                1,
                "cliente_id",
            ),
            ("ventas", "pedidos", "idx_ped_estado", "NONCLUSTERED", False, 2, "estado"),
        ]
        connector = _connector(filas)

        indices = MSSQLScanner(connector).get_indexes()

        query = connector.execute_query.call_args[0][0]
        assert "is_included_column = 0" in query and "is_primary_key = 0" in query
        assert indices == [
            (
                "ventas",
                "pedidos",
                "idx_ped_estado",
                "nonclustered",
                False,
                ["cliente_id", "estado"],
                [False, False],
            )
        ]

    def test_mysql_tipos_completos(self):
        connector = _connector([])
        MySQLScanner(connector).get_columns()
        assert "COLUMN_TYPE" in connector.execute_query.call_args[0][0]

    def test_mssql_tipos_completos(self):
        connector = _connector([])
        MSSQLScanner(connector).get_columns()
        query = connector.execute_query.call_args[0][0]
        assert "c.scale" in query and "'max'" in query


class TestDbml:
    def _schema(self, indice):
        tabla = Table(
            name="pedidos",
            schema="ventas",
            columns=[
                Column(name="estado", type="varchar(20)"),
                Column(name="id", type="int", is_pk=True),
            ],
        )
        return DatabaseSchema(
            name="scv", tables=[tabla], relationships=[], indexes=[indice], metadata={}
        )

    def test_expresion_entre_comillas_invertidas(self):
        indice = Index(
            table="pedidos",
            schema="ventas",
            columns=["lower(estado::text)", "id"],
            name="idx",
            expressions=[True, False],
        )
        dbml = DBMLFormatter(schema=self._schema(indice), metadata={}).format()
        assert "(`lower(estado::text)`, id) [name: 'idx']" in dbml

    def test_comillas_invertidas_de_mysql_y_columnas_escapadas(self):
        """DBML no admite escapar ` dentro de una expresión: se quitan las de MySQL."""
        indice = Index(
            table="pedidos",
            schema="ventas",
            columns=["lower(`estado`)", "NombreCompleto"],
            expressions=[True, False],
        )
        dbml = DBMLFormatter(schema=self._schema(indice), metadata={}).format()
        assert '(`lower(estado)`, "NombreCompleto")' in dbml

    def test_tipo_solo_si_dbml_lo_admite(self):
        btree = Index(
            table="pedidos",
            schema="ventas",
            columns=["id"],
            name="a",
            index_type="btree",
        )
        nonclustered = Index(
            table="pedidos",
            schema="ventas",
            columns=["id"],
            name="b",
            index_type="nonclustered",
        )
        assert (
            "(id) [type: btree, name: 'a']"
            in DBMLFormatter(schema=self._schema(btree), metadata={}).format()
        )
        assert (
            "(id) [name: 'b', note: 'tipo en la base: nonclustered']"
            in DBMLFormatter(schema=self._schema(nonclustered), metadata={}).format()
        )

    def test_parser_lee_la_expresion_con_comas(self, tmp_path):
        path = tmp_path / "e.dbml"
        path.write_text(
            "Table s.t {\n  a int [pk]\n  b int\n  indexes {\n    (`coalesce(a, b)`, "
            "b) [name: 'mix']\n  }\n}\n",
            encoding="utf-8",
        )
        (tabla,) = DBMLParser(str(path)).parse()["tables"]
        (indice,) = tabla.indexes

        assert indice.columns == ["coalesce(a, b)", "b"]
        assert indice.expressions == [True, False]
        assert indice.name == "mix"

    def test_ida_y_vuelta(self, tmp_path):
        indice = Index(
            table="pedidos",
            schema="ventas",
            columns=["lower(estado::text)"],
            name="idx_ped_lower",
            expressions=[True],
        )
        path = tmp_path / "e.dbml"
        path.write_text(
            DBMLFormatter(schema=self._schema(indice), metadata={}).format(),
            encoding="utf-8",
        )

        (tabla,) = DBMLParser(str(path)).parse()["tables"]
        (leido,) = tabla.indexes

        assert (leido.columns, leido.expressions, leido.name) == (
            ["lower(estado::text)"],
            [True],
            "idx_ped_lower",
        )


def test_parser_acepta_comentario_y_columna_suelta(tmp_path):
    path = tmp_path / "c.dbml"
    path.write_text(
        "Table s.t {\n  a int\n  indexes {\n    (a) [unique, name: 'u']  // "
        "comentario\n    a [name: 'suelta']\n  }\n}\n",
        encoding="utf-8",
    )
    (tabla,) = DBMLParser(str(path)).parse()["tables"]
    assert [(i.name, i.columns, i.unique) for i in tabla.indexes] == [
        ("u", ["a"], True),
        ("suelta", ["a"], False),
    ]


def test_validate_rechaza_los_indices_sin_columnas():
    """Sin importar el motor; el formatter ya no inventa columnas, y DBML no los admite
    (A4)."""
    from pathlib import Path

    from scavengr.application import ValidateDBML

    fixture = Path(__file__).parent.parent / "fixtures" / "test-warnings.dbml"
    errores = [e.message for e in ValidateDBML().execute(str(fixture)).get_errors()]

    assert sum("Índice sin columnas" in m for m in errores) == 3


def test_index_sin_expresiones_por_defecto():
    assert Index(table="t", columns=["a", "b"]).expressions == [False, False]
