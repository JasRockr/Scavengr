"""[C4] El parser de DBML lee lo que el formatter escribe: nombres y tipos entre
comillas.

Antes, una columna como `"FechaNacimiento" date` no casaba con el patrón de columnas y
desaparecía sin aviso, y con ella sus datos en `dictionary` y `report`.
"""

import textwrap

import pytest

from scavengr.core.entities import Column, DatabaseSchema, Relationship, Table
from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.infrastructure.parsers import DBMLParser


def _parse(tmp_path, dbml):
    path = tmp_path / "c4.dbml"
    path.write_text(textwrap.dedent(dbml), encoding="utf-8")
    result = DBMLParser(str(path)).parse()
    return {t.name: t for t in result["tables"]}, result["relationships"]


def _col(tabla, nombre):
    (col,) = [c for c in tabla.columns if c.name == nombre]
    return col


class TestColumnas:
    def test_nombres_entre_comillas(self, tmp_path):
        tablas, _ = _parse(
            tmp_path,
            """
            Table public.clientes {
              id integer [pk, not null]
              "FechaNacimiento" date
              "Nombre Completo" varchar(120) [not null]
            }
        """,
        )
        cols = tablas["public.clientes"].columns
        assert [c.name for c in cols] == ["id", "FechaNacimiento", "Nombre Completo"]
        assert _col(tablas["public.clientes"], "Nombre Completo").is_nullable is False

    @pytest.mark.parametrize(
        "linea, tipo",
        [
            ('u "int(10) unsigned"', "int(10) unsigned"),
            (
                't "timestamp(3) with time zone" [not null]',
                "timestamp(3) with time zone",
            ),
            ("e enum('x','y')", "enum('x','y')"),
            ("d decimal(12, 2)", "decimal(12, 2)"),
            ("a text[] [not null]", "text[]"),
            ("n numeric(12,2)", "numeric(12,2)"),
        ],
    )
    def test_tipos(self, tmp_path, linea, tipo):
        tablas, _ = _parse(tmp_path, f"Table s.t {{\n  {linea}\n}}\n")
        (col,) = tablas["s.t"].columns
        assert col.type == tipo
        assert col.is_nullable is ("not null" not in linea)

    def test_atributos_con_comas_y_corchetes_en_cadenas(self, tmp_path):
        """`pk` y `not null` como atributo, no como texto dentro de una nota o un
        default."""
        tablas, _ = _parse(
            tmp_path,
            """
            Table s.t {
              a int [note: 'no es pk, ni not null ] de nada']
              b int [default: `'[x]'`, pk]
              c varchar(10) [note: 'primary key no'] // comentario con [pk]
            }
        """,
        )
        t = tablas["s.t"]
        assert [(c.name, c.is_pk, c.is_nullable) for c in t.columns] == [
            ("a", False, True),
            ("b", True, True),
            ("c", False, True),
        ]

    def test_nota_multilinea_y_llaves_en_cadenas(self, tmp_path):
        """El texto de una nota no son columnas, y una `}` dentro de una cadena no
        cierra la tabla."""
        tablas, _ = _parse(
            tmp_path,
            """
            Table s.t as T [headercolor: #3498DB] {
              a int [default: `'}'`]
              Note: '''
                Texto libre
                con } llave
              '''
              b int
              indexes {
                (a, b) [name: 'ix']
              }
            }
            Table s.u {
              c int
            }
        """,
        )
        assert [c.name for c in tablas["s.t"].columns] == ["a", "b"]
        assert [i.name for i in tablas["s.t"].indexes] == ["ix"]
        assert [c.name for c in tablas["s.u"].columns] == ["c"]


class TestTablasYReferencias:
    def test_tabla_entre_comillas(self, tmp_path):
        tablas, _ = _parse(
            tmp_path,
            """
            Table dbo."Order Details" {
              "Id" int [pk]
            }
            Table "Ventas"."Pedidos" {
              id int
            }
        """,
        )
        assert set(tablas) == {"dbo.Order Details", "Ventas.Pedidos"}
        assert _col(tablas["dbo.Order Details"], "Id").is_pk

    def test_referencias_entre_comillas(self, tmp_path):
        _, refs = _parse(
            tmp_path,
            """
            Table dbo."Clientes" {
              "Id" int [pk]
              a int
              b int
            }
            Table dbo."Order Details" {
              "Id" int [pk]
              cliente int [ref: > dbo."Clientes"."Id"]
              x int
              y int
            }
            Ref: dbo."Order Details".(x, y) > dbo."Clientes".(a, b)
        """,
        )
        assert sorted(
            (r.from_table, tuple(r.columns), r.to_table, tuple(r.ref_columns))
            for r in refs
        ) == [
            ("dbo.Order Details", ("cliente",), "dbo.Clientes", ("Id",)),
            ("dbo.Order Details", ("x", "y"), "dbo.Clientes", ("a", "b")),
        ]


def _schema_con_nombres_raros():
    clientes = Table(
        name="Clientes",
        schema="dbo",
        columns=[
            Column(name="Id", type="int", is_pk=True, is_nullable=False),
            Column(name="NombreCompleto", type="nvarchar(120)"),
            Column(name="saldo", type="int(10) unsigned"),
        ],
    )
    detalle = Table(
        name="Order Details",
        schema="dbo",
        columns=[
            Column(name="Linea Id", type="int", is_pk=True),
            Column(name="ClienteId", type="int"),
        ],
    )
    fk = Relationship(
        from_table="dbo.Order Details",
        from_column="ClienteId",
        to_table="dbo.Clientes",
        to_column="Id",
    )
    return DatabaseSchema(
        name="scv",
        tables=[clientes, detalle],
        relationships=[fk],
        indexes=[],
        metadata={},
    )


class TestFormatter:
    def test_escapa_nombres_de_tabla_que_lo_necesitan(self):
        dbml = DBMLFormatter(schema=_schema_con_nombres_raros(), metadata={}).format()
        assert 'Table dbo."Order Details" {' in dbml
        assert '"ClienteId" int [ref: > dbo.Clientes.Id]' in dbml

    def test_ida_y_vuelta_sin_perder_columnas(self, tmp_path):
        """Todo lo que escribe el formatter vuelve igual al leerlo (C4)."""
        schema = _schema_con_nombres_raros()
        path = tmp_path / "rt.dbml"
        path.write_text(
            DBMLFormatter(schema=schema, metadata={}).format(), encoding="utf-8"
        )

        result = DBMLParser(str(path)).parse()
        leidas = {
            (t.name, c.name, c.type, c.is_pk)
            for t in result["tables"]
            for c in t.columns
        }
        esperadas = {
            (f"{t.schema}.{t.name}", c.name, c.type, c.is_pk)
            for t in schema.tables
            for c in t.columns
        }
        assert leidas == esperadas
        ((rel),) = result["relationships"]
        assert (rel.from_table, rel.columns, rel.to_table, rel.ref_columns) == (
            "dbo.Order Details",
            ["ClienteId"],
            "dbo.Clientes",
            ["Id"],
        )
