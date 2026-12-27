"""[A5] Ningún índice ni comentario de tabla se pierde entre el catálogo y las salidas.

``gate-reviewer`` (27 dic 2026, hallazgos 2 y 3): los índices, las restricciones UNIQUE
y el comentario de la tabla llegaban a ``dictionary`` y ``report`` pero ninguna salida
los mostraba, y el valor por defecto salía limpiado como en el DBML (``((0))`` →
``(0)``). Decisión del autor: mostrarlos antes de la 0.5.0, y el default con el texto
del motor.

- Diccionario (una fila por columna, los mismos 19 campos): ``OBSERVACIONES`` dice en
  qué índices está la columna (por nombre de columna, por una expresión que la nombra o
  en el ``INCLUDE``) y el comentario de su tabla.
- Informe: la sección ``estructura`` (JSON) y la hoja "Estructura" (Excel) con el tipo,
  el comentario y los índices de cada tabla.
"""

import json

import pytest

from scavengr.application import GenerateDictionary, GenerateReport
from scavengr.core.catalog_entities import to_database_schema
from tests.unit.fuente_falsa import catalogo, col, indice, tabla

openpyxl = pytest.importorskip("openpyxl")


@pytest.fixture
def cat():
    clientes = tabla(
        "public",
        "clientes",
        [
            col("id", nullable=False),
            col("email", "character varying(255)"),
            col("nombre", "text"),
            col("saldo", "numeric(12,2)", default="((0))"),
        ],
        pk=["id"],
        comment="Maestro de clientes",
        indices=[
            indice("idx_nombre_email", ["nombre", "email"]),
            indice("idx_lower", [("expr", "lower(email)")], method="btree"),
        ],
        unicos=[("uq_email", ["email"])],
    )
    clientes.indexes[0].include.append("saldo")
    pedidos = tabla("ventas", "pedidos", [col("id", nullable=False)], pk=["id"])
    vista = tabla("ventas", "v_resumen", [col("id")], kind="view")
    return catalogo(clientes, pedidos, vista)


def _filas(cat, tmp_path):
    salida = tmp_path / "d.json"
    resultado = GenerateDictionary().execute(cat, str(salida), "json")
    assert resultado.success, resultado.error_message
    return {
        (f["TABLA"], f["NOMBRE_DATO"]): f
        for f in json.loads(salida.read_text(encoding="utf-8"))
    }


class TestEsquema:
    def test_comentario_tipo_include_y_default_del_motor(self, cat):
        clientes, _, vista = to_database_schema(cat).tables
        assert clientes.comment == "Maestro de clientes"
        assert (clientes.kind, vista.kind) == ("table", "view")
        assert clientes.indexes[0].include == ["saldo"]
        (saldo,) = [c for c in clientes.columns if c.name == "saldo"]
        assert saldo.default == "((0))"

    def test_unique_sin_indice_propio_va_como_indice_unico(self, cat):
        (clientes, *_) = to_database_schema(cat).tables
        unicos = [i for i in clientes.indexes if i.unique]
        assert [(i.name, i.columns) for i in unicos] == [("uq_email", ["email"])]

    def test_unique_con_su_indice_no_se_repite(self):
        uq = tabla(
            "public",
            "t",
            [col("email")],
            indices=[indice("t_email_key", ["email"], unique=True)],
            unicos=[("t_email_key", ["email"])],
        )
        (t,) = to_database_schema(catalogo(uq)).tables
        assert [i.name for i in t.indexes] == ["t_email_key"]


class TestDiccionario:
    def test_indices_de_cada_columna(self, cat, tmp_path):
        filas = _filas(cat, tmp_path)
        email = filas[("public.clientes", "email")]["OBSERVACIONES"]
        assert "🗂 Índice idx_nombre_email (nombre, email)" in email
        assert "🗂 Índice único uq_email (email)" in email
        # Una expresión que nombra la columna
        assert "🗂 Índice idx_lower (lower(email))" in email
        nombre = filas[("public.clientes", "nombre")]["OBSERVACIONES"]
        assert "🗂 Índice idx_nombre_email (nombre, email)" in nombre
        assert "idx_lower" not in nombre

    def test_columna_incluida(self, cat, tmp_path):
        saldo = _filas(cat, tmp_path)[("public.clientes", "saldo")]["OBSERVACIONES"]
        assert "🗂 Incluida en el índice idx_nombre_email" in saldo

    def test_comentario_de_la_tabla_en_cada_fila(self, cat, tmp_path):
        filas = _filas(cat, tmp_path)
        for columna in ("id", "email", "nombre", "saldo"):
            obs = filas[("public.clientes", columna)]["OBSERVACIONES"]
            assert "📋 Tabla: Maestro de clientes" in obs
        assert "📋" not in filas[("ventas.pedidos", "id")]["OBSERVACIONES"]

    def test_default_con_el_texto_del_motor(self, cat, tmp_path):
        saldo = _filas(cat, tmp_path)[("public.clientes", "saldo")]["OBSERVACIONES"]
        assert "🔧 Default: ((0))" in saldo

    def test_sigue_con_19_campos(self, cat, tmp_path):
        fila = _filas(cat, tmp_path)[("public.clientes", "id")]
        assert len(fila) == 19


class TestInforme:
    def _analisis(self, cat, tmp_path):
        salida = tmp_path / "r.json"
        resultado = GenerateReport(version="x").execute(cat, str(salida))
        assert resultado.success, resultado.error_message
        return json.loads(salida.read_text(encoding="utf-8"))["analisis"]

    def test_estructura_en_el_json(self, cat, tmp_path):
        estructura = {
            e["tabla"]: e for e in self._analisis(cat, tmp_path)["estructura"]
        }
        assert list(estructura) == [
            "public.clientes",
            "ventas.pedidos",
            "ventas.v_resumen",
        ]
        clientes = estructura["public.clientes"]
        assert clientes["tipo"] == "tabla"
        assert clientes["comentario"] == "Maestro de clientes"
        assert clientes["indices"] == [
            {
                "nombre": "idx_nombre_email",
                "unico": False,
                "metodo": None,
                "elementos": ["nombre", "email"],
                "incluye": ["saldo"],
            },
            {
                "nombre": "idx_lower",
                "unico": False,
                "metodo": "BTREE",
                "elementos": ["lower(email)"],
                "incluye": [],
            },
            {
                "nombre": "uq_email",
                "unico": True,
                "metodo": None,
                "elementos": ["email"],
                "incluye": [],
            },
        ]
        assert estructura["ventas.v_resumen"]["tipo"] == "vista"
        assert estructura["ventas.pedidos"]["indices"] == []

    def test_hoja_estructura_en_el_excel(self, cat, tmp_path):
        salida = tmp_path / "r.xlsx"
        resultado = GenerateReport(version="x").execute(cat, str(salida))
        assert resultado.success, resultado.error_message
        libro = openpyxl.load_workbook(salida)
        assert "Estructura" in libro.sheetnames
        textos = {
            celda.value
            for fila in libro["Estructura"].iter_rows()
            for celda in fila
            if celda.value is not None
        }
        for esperado in (
            "public.clientes",
            "Maestro de clientes",
            "idx_nombre_email",
            "idx_lower",
            "uq_email",
            "nombre, email",
            "lower(email)",
            "ventas.v_resumen",
        ):
            assert esperado in textos, esperado
