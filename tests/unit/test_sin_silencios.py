"""[N19–N26] Nada se descarta ni se transforma en silencio.

Lo que la base tiene y DBML no puede representar va comentado (o como nota) en el DBML y
avisado en el resultado; lo que esta versión no extrae, listado al inicio del DBML y
avisado con su recuento. En todos los casos el DBML sigue siendo válido.
"""

import textwrap
from unittest import mock

from scavengr.application import (
    ExtractMetadata,
    GenerateDictionary,
    GenerateReport,
    ValidateDBML,
)
from scavengr.core.entities import Column, DatabaseSchema, Index, Table
from scavengr.infrastructure.database.scanners import (
    MSSQLScanner,
    MySQLScanner,
    PostgreSQLScanner,
)
from scavengr.infrastructure.parsers import DBMLParser
from tests.unit.fuente_falsa import (
    catalogo,
    col,
    fk,
    formateador,
    fuente,
    indice,
    tabla,
)


def _extraer(tmp_path, *tablas, no_extraidos=()):
    config = {
        "type": "postgresql",
        "host": "h",
        "name": "scv",
        "user": "u",
        "password": "p",
    }
    salida = tmp_path / "e.dbml"
    with fuente(catalogo(*tablas, no_extraidos=no_extraidos)):
        result = ExtractMetadata(config).execute(str(salida))
    assert result.success, result.error_message
    assert ValidateDBML().execute(str(salida)).get_errors() == [], (
        "el DBML debe seguir siendo válido"
    )
    return result, salida.read_text(encoding="utf-8")


def _aviso(result, *partes):
    encontrados = [w for w in result.warnings if all(p in w for p in partes)]
    assert encontrados, result.warnings
    return encontrados[0]


def test_n19_fk_hacia_tabla_no_extraida(tmp_path):
    result, dbml = _extraer(
        tmp_path,
        tabla(
            "public",
            "a",
            [col("id", "int"), col("b_id", "int")],
            fks=[fk(["b_id"], "otro", "b", ["id"], "fk_ab")],
        ),
    )
    assert "// Ref fk_ab: public.a.b_id > otro.b.id" in dbml
    assert "[ref:" not in dbml
    _aviso(result, "fk_ab", "otro.b")


def test_n20_pk_con_columnas_que_la_tabla_no_muestra(tmp_path):
    result, dbml = _extraer(
        tmp_path,
        tabla("public", "a", [col("id", "int")]),
        tabla("otro", "z", [col("nombre", "text")], pk=["id"]),
    )
    assert "// PK de otro.z: (id)" in dbml
    _aviso(result, "otro.z", "PK")


def test_n20_indice_de_tabla_que_no_esta_en_el_dbml():
    """El formatter comenta la tabla sin columnas visibles y su índice."""
    indice = Index(table="z", schema="otro", columns=["id"], name="ix_z", unique=True)
    formatter = formateador(DatabaseSchema(name="x", tables=[], indexes=[indice]), {})
    dbml = formatter.format()
    assert "// Tabla otro.z: sin columnas visibles" in dbml
    assert "// Índice de otro.z: (id) [unique, name: 'ix_z']" in dbml
    assert any("otro.z" in gap and "sus índices" in gap for gap in formatter.gaps)


def test_n21_tipo_de_indice_que_dbml_no_admite():
    tabla = Table(name="t", schema="s", columns=[Column(name="tags", type="text[]")])
    indice = Index(
        table="t", schema="s", columns=["tags"], name="ix_gin", index_type="gin"
    )
    dbml = formateador(
        DatabaseSchema(name="x", tables=[tabla], indexes=[indice]), {}
    ).format()
    assert "(tags) [name: 'ix_gin', note: 'tipo en la base: gin']" in dbml


def test_n22_default_con_comilla_invertida(tmp_path):
    result, dbml = _extraer(
        tmp_path,
        tabla(
            "public", "a", [col("id", "int"), col("s", "text", default="'a`b'::text")]
        ),
    )
    assert (
        "  s text // default en la base: 'a`b'::text (DBML no admite ` dentro de una "
        "expresión)" in dbml
    )
    _aviso(result, "public.a.s", "comilla invertida")


def test_n23_nombre_con_comillas_dobles(tmp_path):
    result, dbml = _extraer(
        tmp_path,
        tabla(
            "public",
            "a",
            [col("id", "int"), col('raro"nombre', "int")],
            indices=[indice("ix_raro", ['raro"nombre'], method="btree")],
        ),
    )
    assert "\"raro'nombre\" int [note: 'nombre en la base: raro\"nombre']" in dbml
    assert "(\"raro'nombre\") [type: btree, name: 'ix_raro']" in dbml
    _aviso(result, 'raro"nombre', "comillas dobles")


def test_n25_expresion_de_mysql_conserva_el_original():
    tabla = Table(
        name="t", schema="s", columns=[Column(name="nombre", type="varchar(50)")]
    )
    indice = Index(
        table="t",
        schema="s",
        columns=["lower(`nombre`)"],
        expressions=[True],
        name="ix_f",
        index_type="btree",
    )
    dbml = formateador(
        DatabaseSchema(name="x", tables=[tabla], indexes=[indice]), {}
    ).format()
    assert (
        "(`lower(nombre)`) [type: btree, name: 'ix_f', note: 'expresión en la base: "
        "lower(`nombre`)']" in dbml
    )


def test_n26_objetos_no_extraidos(tmp_path):
    """Vista, tabla particionada y comentarios ya van en el DBML (M2, PR 1d); la
    lista de no extraídos queda para lo que el catálogo tampoco trae."""
    result, dbml = _extraer(
        tmp_path,
        tabla(
            "public",
            "clientes",
            [col("id", "int"), col("email", "text", comment="Correo")],
            comment="Maestro",
        ),
        tabla("public", "eventos", [col("id", "int")], kind="partitioned_table"),
        tabla("ventas", "v_resumen", [col("total", "numeric")], kind="view"),
        no_extraidos=[("tabla sin columnas", "public.vacia")],
    )
    aviso = _aviso(result, "no extrae")
    assert "1 tabla sin columnas" in aviso
    for parte in ("vista", "particionada", "comentario"):
        assert parte not in aviso
    assert "// Objetos de la base que esta versión no extrae:" in dbml
    assert "//   tabla sin columnas: public.vacia" in dbml
    assert "Table ventas.v_resumen {" in dbml and "Note: 'Vista en la base'" in dbml
    assert "email text [note: 'Correo']" in dbml


class TestEscaneresNoExtraido:
    def test_postgresql(self):
        connector = mock.MagicMock()
        connector.execute_query.return_value = [("vista", "ventas.v_resumen")]
        assert PostgreSQLScanner(connector).get_unextracted_objects() == [
            ("vista", "ventas.v_resumen")
        ]
        query = connector.execute_query.call_args[0][0]
        assert (
            "relkind" in query and "pg_description" in query and "pg_trigger" in query
        )

    def test_mysql(self):
        connector = mock.MagicMock()
        connector.execute_query.return_value = []
        MySQLScanner(connector).get_unextracted_objects()
        query = connector.execute_query.call_args[0][0]
        assert (
            "VIEWS" in query
            and "TABLE_COMMENT" in query
            and "ROUTINES" in query
            and "TRIGGERS" in query
        )

    def test_mssql(self):
        connector = mock.MagicMock()
        connector.execute_query.return_value = []
        MSSQLScanner(connector).get_unextracted_objects()
        query = connector.execute_query.call_args[0][0]
        assert (
            "sys.views" in query
            and "MS_Description" in query
            and "sys.triggers" in query
        )


class TestParser:
    DBML = textwrap.dedent("""
        Table s.a {
          id int [pk]
          b_id int [unique, default: 3, note: 'nota con \\'comilla\\'']
          estado varchar(10) [default: `'nuevo'::character varying`]
        }
        Table s.b {
          id int [pk]
        }
        Ref fk_ab {
          s.a.b_id > s.b.id
        }
        Enum s.estado {
          activo
        }
        TableGroup ventas {
          s.a
        }
    """)

    def _parse(self, tmp_path):
        path = tmp_path / "p.dbml"
        path.write_text(self.DBML, encoding="utf-8")
        return path, DBMLParser(str(path)).parse()

    def test_n24_ref_en_formato_largo(self, tmp_path):
        _, result = self._parse(tmp_path)
        ((rel),) = result["relationships"]
        assert (rel.from_table, rel.columns, rel.to_table, rel.ref_columns) == (
            "s.a",
            ["b_id"],
            "s.b",
            ["id"],
        )

    def test_n24_lee_default_y_nota(self, tmp_path):
        _, result = self._parse(tmp_path)
        cols = {c.name: c for t in result["tables"] for c in t.columns}
        assert (cols["b_id"].default, cols["b_id"].note) == ("3", "nota con 'comilla'")
        assert cols["estado"].default == "'nuevo'::character varying"

    def test_n24_avisa_lo_que_no_lee(self, tmp_path):
        path, result = self._parse(tmp_path)
        (aviso,) = result["warnings"]
        assert "1 Enum (s.estado)" in aviso and "1 TableGroup (ventas)" in aviso

        # Desde el 1e, dictionary y report leen el catálogo: el aviso es el del lector,
        # con los mismos nombres
        dic = GenerateDictionary().execute(str(path), str(tmp_path / "d.json"), "json")
        rep = GenerateReport().execute(str(path), str(tmp_path / "r.json"))
        for avisos in (dic.warnings, rep.warnings):
            (lector,) = [a for a in avisos if "no representa" in a]
            assert "1 enum (s.estado)" in lector and "1 TableGroup (ventas)" in lector
