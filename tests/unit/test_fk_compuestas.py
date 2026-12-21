"""[C2][N12] FK con esquema, compuestas y en orden, sin depender del laboratorio."""

import json

import pytest

from scavengr.application import GenerateDictionary, ValidateDBML
from scavengr.core.entities import Column, DatabaseSchema, Relationship, Table
from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.infrastructure.parsers import DBMLParser


def _col(name, pk=False):
    return Column(name=name, type="int", is_pk=pk, is_nullable=not pk)


def _schema():
    """Dos `clientes` en esquemas distintos, una FK entre esquemas y una compuesta."""
    tables = [
        Table(name="clientes", schema="public", columns=[_col("id", pk=True)]),
        Table(name="clientes", schema="rrhh", columns=[_col("codigo", pk=True)]),
        Table(
            name="empleados",
            schema="rrhh",
            columns=[_col("id", pk=True), _col("cliente_codigo")],
        ),
        Table(
            name="pedidos",
            schema="ventas",
            columns=[_col("id", pk=True), _col("cliente_id")],
        ),
        Table(
            name="items",
            schema="ventas",
            columns=[_col("pedido_id", pk=True), _col("linea", pk=True)],
        ),
        Table(
            name="items_hist",
            schema="ventas",
            columns=[_col("pedido_id"), _col("linea")],
        ),
    ]
    relationships = [
        Relationship("ventas.pedidos", "cliente_id", "public.clientes", "id"),
        Relationship("rrhh.empleados", "cliente_codigo", "rrhh.clientes", "codigo"),
        Relationship(
            "ventas.items_hist",
            "pedido_id",
            "ventas.items",
            "pedido_id",
            columns=["pedido_id", "linea"],
            ref_columns=["pedido_id", "linea"],
        ),
    ]
    return DatabaseSchema(
        name="scv", tables=tables, relationships=relationships, indexes=[], metadata={}
    )


def _fk_set(relationships):
    return {
        (r.from_table, tuple(r.columns), r.to_table, tuple(r.ref_columns))
        for r in relationships
    }


@pytest.fixture
def dbml(tmp_path):
    path = tmp_path / "e.dbml"
    path.write_text(
        DBMLFormatter(schema=_schema(), metadata={}).format(), encoding="utf-8"
    )
    return path


class TestRelationship:
    def test_una_columna_por_defecto(self):
        rel = Relationship("a.t", "x", "a.u", "y")
        assert (rel.columns, rel.ref_columns, rel.is_composite) == (["x"], ["y"], False)

    def test_compuesta_en_orden(self):
        rel = Relationship(
            "a.t", "x", "a.u", "y", columns=["x", "z"], ref_columns=["y", "w"]
        )
        assert rel.column_pairs() == [("x", "y"), ("z", "w")]

    def test_columnas_desparejas_es_error(self):
        with pytest.raises(ValueError):
            Relationship("a.t", "x", "a.u", "y", columns=["x", "z"])


class TestFormatter:
    def test_compuesta_como_ref_de_nivel_superior(self, dbml):
        texto = dbml.read_text(encoding="utf-8")
        assert (
            "Ref: ventas.items_hist.(pedido_id, linea) > ventas.items.(pedido_id, "
            "linea)" in texto
        )
        # Nada de una ref inline por cada columna de la compuesta
        assert "ref: > ventas.items.linea" not in texto
        assert "ref: > ventas.items.pedido_id" not in texto

    def test_fk_al_esquema_correcto(self, dbml):
        """La FK de rrhh.empleados va a rrhh.clientes, no a la primera `clientes`."""
        texto = dbml.read_text(encoding="utf-8")
        assert "cliente_codigo int [ref: > rrhh.clientes.codigo]" in texto
        assert "cliente_id int [ref: > public.clientes.id]" in texto


class TestParser:
    def test_lee_inline_y_compuestas_una_vez(self, dbml):
        leidas = DBMLParser(str(dbml)).parse()["relationships"]
        assert _fk_set(leidas) == _fk_set(_schema().relationships)

    def test_inline_y_ref_de_la_misma_fk_cuentan_una(self, tmp_path):
        path = tmp_path / "d.dbml"
        path.write_text(
            "Table a {\n  id int [pk]\n}\nTable b {\n  a_id int [ref: > "
            "a.id]\n}\nRef: b.a_id > a.id\n",
            encoding="utf-8",
        )
        assert len(DBMLParser(str(path)).parse()["relationships"]) == 1


class TestCasosDeUso:
    def test_validate_cuenta_todas(self, dbml):
        assert ValidateDBML().execute(str(dbml)).relationships_count == 3

    def test_validate_revisa_cada_columna_de_la_compuesta(self, tmp_path):
        path = tmp_path / "roto.dbml"
        path.write_text(
            "Table s.a {\n  x int [pk]\n  y int [pk]\n}\nTable s.b {\n  x int\n}\n"
            "Ref: s.b.(x, z) > s.a.(x, y)\n",
            encoding="utf-8",
        )
        errores = [i.message for i in ValidateDBML().execute(str(path)).get_errors()]
        assert any("'s.b.z'" in e for e in errores), errores

    def test_diccionario_empareja_cada_columna(self, dbml, tmp_path):
        salida = tmp_path / "d.json"
        assert GenerateDictionary().execute(str(dbml), str(salida), "json").success
        filas = {
            (f["TABLA"], f["NOMBRE_DATO"]): f
            for f in json.loads(salida.read_text(encoding="utf-8"))
        }
        for columna in ("pedido_id", "linea"):
            fila = filas[("ventas.items_hist", columna)]
            assert (fila["TABLA_MAESTRA"], fila["CAMPO_MAESTRO"]) == (
                "ventas.items",
                columna,
            )
        fila = filas[("rrhh.empleados", "cliente_codigo")]
        assert (fila["TABLA_MAESTRA"], fila["CAMPO_MAESTRO"]) == (
            "rrhh.clientes",
            "codigo",
        )
