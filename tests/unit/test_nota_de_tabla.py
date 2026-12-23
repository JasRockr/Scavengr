"""La nota de una tabla (``Note:``) se lee del DBML, y una vista no pide PK (PR 1d).

El escritor deja las vistas como ``Table`` con la nota ``Vista en la base`` (M2).
Antes, el parser tomaba como nota el primer comentario ``//`` del bloque y
``validate`` avisaba que la vista no tenía PK, que una vista nunca tiene.
"""

from scavengr.application import ValidateDBML
from scavengr.infrastructure.parsers import DBMLParser

DBML = """\
Table s.t {
  id int [pk]
  a int // default en la base: x
}

Table s.v {
  a int

  Note: 'Vista en la base'
}

Table s.larga {
  a int

  Note: '''Tabla particionada
Del cliente O\\'Brien'''
}

Table s.sin_pk {
  a int
}
"""


def _tablas(tmp_path):
    path = tmp_path / "e.dbml"
    path.write_text(DBML, encoding="utf-8")
    return path, {t.name: t for t in DBMLParser(str(path)).parse()["tables"]}


def test_lee_la_nota_de_la_tabla(tmp_path):
    _, tablas = _tablas(tmp_path)
    assert tablas["s.v"].note == "Vista en la base"
    assert tablas["s.larga"].note == "Tabla particionada\nDel cliente O'Brien"


def test_un_comentario_no_es_la_nota(tmp_path):
    _, tablas = _tablas(tmp_path)
    assert tablas["s.t"].note is None


def test_la_vista_no_pide_pk(tmp_path):
    path, _ = _tablas(tmp_path)
    avisos = [i.message for i in ValidateDBML().execute(str(path)).get_warnings()]
    assert "Tabla 's.v' no tiene primary key definida" not in avisos
    assert "Tabla 's.sin_pk' no tiene primary key definida" in avisos
    assert "Tabla 's.larga' no tiene primary key definida" in avisos


def test_nota_de_columna_de_varias_lineas_sin_escapes(tmp_path):
    """El escritor escapa cada ``'`` también dentro de ``'''``; el parser lo deshace."""
    path = tmp_path / "c.dbml"
    path.write_text(
        "Table s.t {\n  a int [note: '''uno\nO\\'Brien''']\n}\n", encoding="utf-8"
    )
    (tabla,) = DBMLParser(str(path)).parse()["tables"]
    assert tabla.columns[0].note == "uno\nO'Brien"


def test_el_informe_no_pide_pk_a_una_vista():
    """Integridad, 1FN y recomendaciones miran solo las tablas: una vista no tiene
    PK."""
    from scavengr.core.entities import Column, DatabaseSchema, Table
    from scavengr.core.services import StatisticsAnalyzerService

    tabla = Table(name="s.t", columns=[Column(name="id", type="int", is_pk=True)])
    vista = Table(
        name="s.v", columns=[Column(name="a", type="int")], note="Vista en la base"
    )
    assert vista.is_view and not tabla.is_view
    stats = StatisticsAnalyzerService().analyze_schema(
        DatabaseSchema(tables=[tabla, vista])
    )
    assert stats["calidad_datos"]["integridad_referencial"]["score"] == 100.0
    assert stats["normalizacion"]["1fn_compliance"]["score"] == 100.0
    assert not [
        r for r in stats["recomendaciones"] if "s.v" in r.get("tablas_afectadas", [])
    ]
