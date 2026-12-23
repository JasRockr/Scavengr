"""El DBML se escribe directo del catálogo ``scavengr.catalog/v1`` (PR 1d, D9).

Vistas, tablas particionadas y particiones van como ``Table`` con una nota; los
comentarios de tablas y columnas, como notas (M2). Lo que DBML no puede
representar va comentado y avisado en ``gaps``, nunca se calla.
"""

import pytest

from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.infrastructure.parsers.dbml_syntax import check_dbml
from tests.unit.fuente_falsa import catalogo, col, fk, indice, tabla


def _dbml(cat, **kwargs):
    formatter = DBMLFormatter(cat, **kwargs)
    text = formatter.format()
    assert check_dbml(text) is None, text
    return text, formatter


def _tienda():
    return catalogo(
        tabla(
            "public",
            "clientes",
            [
                col("id", nullable=False),
                col("email", "varchar(255)", comment="Correo de contacto"),
            ],
            pk=["id"],
            comment="Maestro de clientes",
        ),
        tabla(
            "public",
            "eventos",
            [col("id", "bigint"), col("fecha", "date")],
            kind="partitioned_table",
        ),
        tabla(
            "public",
            "eventos_2026",
            [col("id", "bigint"), col("fecha", "date")],
            kind="partition",
            partition_of="public.eventos",
        ),
        tabla(
            "ventas",
            "v_resumen",
            [col("cliente_id"), col("total", "numeric")],
            kind="view",
        ),
        no_extraidos=[("trigger", "public.clientes.tg_auditoria")],
    )


class TestM2EnElDbml:
    def test_vista_como_tabla_con_nota(self):
        text, _ = _dbml(_tienda())
        bloque = text.split("Table ventas.v_resumen {", 1)[1].split("\n}", 1)[0]
        assert "  cliente_id integer" in bloque
        assert "  Note: 'Vista en la base'" in bloque

    def test_tabla_particionada_y_su_particion(self):
        text, _ = _dbml(_tienda())
        padre = text.split("Table public.eventos {", 1)[1].split("\n}", 1)[0]
        hija = text.split("Table public.eventos_2026 {", 1)[1].split("\n}", 1)[0]
        assert "  Note: 'Tabla particionada'" in padre
        assert "  Note: 'Partición de public.eventos'" in hija

    def test_comentarios_de_tabla_y_columna_como_notas(self):
        text, _ = _dbml(_tienda())
        assert "  email varchar(255) [note: 'Correo de contacto']" in text
        clientes = text.split("Table public.clientes {", 1)[1].split("\n}", 1)[0]
        assert "  Note: 'Maestro de clientes'" in clientes

    def test_ya_no_van_como_no_extraidos(self):
        text, formatter = _dbml(_tienda())
        cabecera = text.split("Table ", 1)[0]
        assert "// Objetos de la base que esta versión no extrae:" in cabecera
        assert "//   trigger: public.clientes.tg_auditoria" in cabecera
        assert "vista" not in cabecera and "comentario" not in cabecera
        assert "tabla particionada" not in cabecera
        assert formatter.unextracted == [("trigger", "public.clientes.tg_auditoria")]

    def test_recuentos_de_lo_que_va_en_el_dbml(self):
        text, formatter = _dbml(_tienda())
        assert formatter.counts.tables == 4
        assert formatter.counts.columns == 8
        assert "    * 4 Tablas" in text and "    * 8 Campos" in text

    def test_nota_de_tabla_con_tipo_y_comentario(self):
        cat = catalogo(
            tabla("ventas", "v", [col("a")], kind="view", comment="Resumen diario")
        )
        text, _ = _dbml(cat)
        assert "  Note: '''Vista en la base\nResumen diario'''" in text


class TestNotasDificiles:
    """Lo que ``@dbml/core`` acepta, comprobado en el spike del 1d: solo ``\\'`` es
    un escape; un texto de varias líneas va entre ``'''`` y sin sangría, porque
    ``@dbml/core`` la conserva como parte del texto."""

    def _nota_columna(self, comentario):
        cat = catalogo(tabla("s", "t", [col("a", comment=comentario)]))
        text, formatter = _dbml(cat)
        return text.split("  a integer ", 1)[1].split("\n}", 1)[0], formatter

    def test_comilla_simple(self):
        nota, _ = self._nota_columna("O'Brien")
        assert nota == "[note: 'O\\'Brien']"

    def test_varias_lineas_y_comillas_triples(self):
        nota, _ = self._nota_columna("uno\ndos con ''' y 'x'")
        assert nota == "[note: '''uno\ndos con \\'\\'\\' y \\'x\\'''']"

    def test_fin_de_linea_de_windows(self):
        nota, _ = self._nota_columna("uno\r\ndos")
        assert nota == "[note: '''uno\ndos''']"

    def test_barra_invertida_en_medio_queda_igual(self):
        nota, formatter = self._nota_columna("C:\\temp\\x")
        assert nota == "[note: 'C:\\temp\\x']"
        assert formatter.gaps == []

    def test_barra_invertida_al_final_se_avisa(self):
        nota, formatter = self._nota_columna("termina en \\")
        assert nota == "[note: 'termina en \\ ']"
        assert len(formatter.gaps) == 1
        assert "s.t.a" in formatter.gaps[0]
        assert "barra invertida" in formatter.gaps[0]


class TestUnicos:
    def test_unique_sin_indice_va_como_indice_unico(self):
        cat = catalogo(
            tabla(
                "s",
                "t",
                [col("a"), col("b")],
                unicos=[("uq_ab", ["a", "b"])],
            )
        )
        text, _ = _dbml(cat)
        assert "    (a, b) [unique, name: 'uq_ab']" in text

    def test_unique_con_su_indice_no_se_repite(self):
        cat = catalogo(
            tabla(
                "s",
                "t",
                [col("a")],
                unicos=[("t_a_key", ["a"])],
                indices=[indice("t_a_key", ["a"], unique=True, method="btree")],
            )
        )
        text, _ = _dbml(cat)
        assert text.count("t_a_key") == 1


class TestLoQueNoSeVe:
    """Columnas que el usuario no ve: comentado y avisado, nunca DBML inválido."""

    def test_tabla_sin_columnas_visibles(self):
        cat = catalogo(
            tabla("s", "oculta", [], pk=["id"]),
            tabla("s", "t", [col("a")]),
        )
        text, formatter = _dbml(cat)
        assert "Table s.oculta" not in text
        assert "// Tabla s.oculta: sin columnas visibles" in text
        assert any(
            "s.oculta" in gap and "sin columnas" in gap for gap in formatter.gaps
        )

    def test_indice_sobre_una_columna_que_no_se_ve(self):
        cat = catalogo(
            tabla(
                "dbo",
                "clientes",
                [col("id")],
                indices=[indice("ix_codigo", ["codigo"])],
            )
        )
        text, formatter = _dbml(cat)
        assert "indexes" not in text
        assert "// Índice de dbo.clientes: (codigo) [name: 'ix_codigo']" in text
        assert any("ix_codigo" in gap for gap in formatter.gaps)

    def test_fk_desde_una_columna_que_no_se_ve(self):
        cat = catalogo(
            tabla("s", "a", [col("id")], pk=["id"]),
            tabla(
                "s",
                "b",
                [col("x")],
                fks=[fk(["a_id"], "s", "a", ["id"], nombre="fk_b_a")],
            ),
        )
        text, formatter = _dbml(cat)
        assert "ref:" not in text
        assert "// Ref fk_b_a: s.b.a_id > s.a.id" in text
        assert any("fk_b_a" in gap for gap in formatter.gaps)


class TestCabecera:
    def test_motor_y_base_salen_del_catalogo(self):
        text, _ = _dbml(
            catalogo(tabla("dbo", "t", [col("a")]), motor="mssql", base="ventas"),
            project_name="Sistema",
        )
        assert 'Project "Sistema" {' in text
        assert '  database_type: "mssql"' in text
        assert '    # "ventas" Base de Datos' in text

    def test_avisos_de_visibilidad_del_catalogo(self):
        from scavengr.catalog import CatalogWarning

        cat = catalogo(
            tabla("s", "t", [col("a")]),
            avisos=[
                CatalogWarning(
                    code="hidden_defaults",
                    message="El usuario no ve 2 valores por defecto.",
                )
            ],
        )
        text, _ = _dbml(cat)
        assert "// Avisos de visibilidad: este DBML puede estar incompleto." in text
        assert "//   El usuario no ve 2 valores por defecto." in text

    def test_sin_catalogo_es_un_error_tipado(self):
        from scavengr.utils.exceptions import InvalidSchema

        with pytest.raises(InvalidSchema):
            DBMLFormatter(None).format()  # type: ignore[arg-type]
