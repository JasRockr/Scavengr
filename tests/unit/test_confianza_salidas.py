"""Confianza y explicación de la sensibilidad en todas las salidas (PR 2c2) [C5].

Puerta de la Fase 2: ``confidence`` y la explicación de cada clasificación visibles en
todas las salidas. Decisiones del autor:

- D3: el diccionario suma ``CONFIANZA`` y ``EXPLICACION_SENSIBILIDAD`` al lado de
  ``SENSIBILIDAD`` (21 campos).
- D7: la confianza va como número de 0 a 1 en el catálogo y como etiqueta (alta, media
  o baja) en el diccionario y el informe.
- D4 y 30 dic 2026: el catálogo lleva ``classification`` opcional por columna, que
  ``extract`` y ``sg.scan`` llenan siempre al extraer.
"""

from __future__ import annotations

import csv
import json
from unittest import mock

import pytest
from sqlalchemy import Engine

import scavengr as sg
from scavengr.application import ExtractMetadata, GenerateDictionary, GenerateReport
from scavengr.application.classification import classify_catalog
from scavengr.catalog import Catalog, ColumnClassification, json_schema
from scavengr.infrastructure.source import ScanResult
from tests.unit.fuente_falsa import catalogo, col, fuente, tabla

openpyxl = pytest.importorskip("openpyxl")

ETIQUETAS = {"alta", "media", "baja"}


@pytest.fixture
def cat() -> Catalog:
    return catalogo(
        tabla(
            "public",
            "clientes",
            [col("id", nullable=False), col("email", "text"), col("c1", "text")],
            pk=["id"],
        ),
        tabla("public", "productos", [col("nombre", "text")]),
    )


def _filas(cat, tmp_path, formato="json"):
    salida = tmp_path / f"d.{formato if formato != 'excel' else 'xlsx'}"
    resultado = GenerateDictionary().execute(cat, str(salida), formato)
    assert resultado.success, resultado.error_message
    return resultado, salida


class TestDiccionario:
    def test_dos_campos_al_lado_de_sensibilidad(self, cat, tmp_path):
        _, salida = _filas(cat, tmp_path)
        filas = json.loads(salida.read_text(encoding="utf-8"))
        assert len(filas[0]) == 21
        claves = list(filas[0])
        i = claves.index("SENSIBILIDAD")
        assert claves[i + 1 : i + 3] == ["CONFIANZA", "EXPLICACION_SENSIBILIDAD"]
        por_columna = {f["NOMBRE_DATO"]: f for f in filas}
        email = por_columna["email"]
        assert (email["SENSIBILIDAD"], email["CONFIANZA"]) == ("ALTO", "alta")
        assert email["EXPLICACION_SENSIBILIDAD"].startswith("Coincide con «email»")
        nombre = por_columna["nombre"]
        assert nombre["SENSIBILIDAD"] == "BAJO"
        assert "productos" in nombre["EXPLICACION_SENSIBILIDAD"]
        assert por_columna["c1"]["CONFIANZA"] == "baja"
        assert {f["CONFIANZA"] for f in filas} <= ETIQUETAS

    def test_conteo_de_confianza(self, cat, tmp_path):
        resultado, _ = _filas(cat, tmp_path)
        assert set(resultado.confidence_counts) == ETIQUETAS
        assert sum(resultado.confidence_counts.values()) == resultado.entries_count

    def test_csv_y_excel(self, cat, tmp_path):
        _, salida = _filas(cat, tmp_path, "csv")
        with salida.open(encoding="utf-8-sig", newline="") as f:
            cabecera = next(csv.reader(f))
        assert {"CONFIANZA", "EXPLICACION_SENSIBILIDAD"} <= set(cabecera)
        _, salida = _filas(cat, tmp_path, "excel")
        hoja = openpyxl.load_workbook(salida).active
        cabecera = [c.value for c in hoja[1]]
        assert {"CONFIANZA", "EXPLICACION_SENSIBILIDAD"} <= set(cabecera)


class TestInforme:
    def test_json(self, cat, tmp_path):
        salida = tmp_path / "r.json"
        resultado = GenerateReport(version="x").execute(cat, str(salida))
        assert resultado.success, resultado.error_message
        seguridad = json.loads(salida.read_text(encoding="utf-8"))["analisis"][
            "seguridad_sensibilidad"
        ]
        assert set(seguridad["distribucion_confianza"]) == ETIQUETAS
        sensibles = {c["columna"]: c for c in seguridad["columnas_sensibles"]}
        assert set(sensibles) == {"email"}
        email = sensibles["email"]
        assert email["tabla"] == "public.clientes"
        assert (email["nivel"], email["confianza"]) == ("ALTO", "alta")
        assert 0 <= email["confianza_valor"] <= 1
        assert email["explicacion"].startswith("Coincide con «email»")
        revisar = {c["columna"] for c in seguridad["revisar"]}
        assert revisar == {"c1"}  # nombre opaco: confianza baja

    def test_excel(self, cat, tmp_path):
        salida = tmp_path / "r.xlsx"
        assert GenerateReport(version="x").execute(cat, str(salida)).success
        hoja = openpyxl.load_workbook(salida)["Seguridad"]
        valores = [c.value for fila in hoja.iter_rows() for c in fila if c.value]
        for texto in ("Confianza", "Explicación", "email", "alta", "c1"):
            assert texto in valores, texto


class TestCatalogo:
    def test_campo_opcional_en_v1(self):
        propiedades = json_schema()["$defs"]["Column"]["properties"]
        assert "classification" in propiedades
        assert "classification" not in json_schema()["$defs"]["Column"].get(
            "required", []
        )

    def test_clasifica_cada_columna(self, cat):
        clasificado = classify_catalog(cat)
        for t in clasificado.tables:
            for c in t.columns:
                assert isinstance(c.classification, ColumnClassification)
                assert 0 <= c.classification.confidence <= 1
                assert c.classification.explanation
        (clientes, productos) = clasificado.tables
        email = clientes.columns[1].classification
        assert (email.level, email.category, email.package) == (
            "ALTO",
            "personal",
            "co-ley1581",
        )
        assert "ley1581-art3c" in email.sources
        assert productos.columns[0].classification.level == "BAJO"
        # el original no cambia
        assert cat.tables[0].columns[1].classification is None

    def test_un_catalogo_sin_clasificacion_sigue_siendo_valido(self, cat):
        texto = cat.model_dump_json(by_alias=True)
        assert "classification" in texto  # null
        assert (
            Catalog.model_validate_json(texto).tables[0].columns[0].classification
            is None
        )

    def test_extract_lo_llena(self, cat, tmp_path):
        salida = tmp_path / "e.json"
        with fuente(cat):
            resultado = ExtractMetadata(
                {"type": "postgresql", "host": "h", "database": "scv"},
                use_cache=False,
            ).execute(str(salida))
        assert resultado.success, resultado.error_message
        datos = json.loads(salida.read_text(encoding="utf-8"))
        niveles = {
            c["name"]: c["classification"]["level"]
            for t in datos["tables"]
            for c in t["columns"]
        }
        assert niveles == {
            "id": "BAJO",
            "email": "ALTO",
            "c1": "BAJO",
            "nombre": "BAJO",
        }
        assert resultado.catalog.tables[0].columns[1].classification.level == "ALTO"

    def test_extract_clasifica_lo_que_sale_de_la_cache(self, cat, tmp_path):
        """Una entrada de la caché escrita por la 0.5.0 no trae la clasificación."""
        salida = tmp_path / "c.json"
        with mock.patch.object(ExtractMetadata, "_cached_catalog", return_value=cat):
            resultado = ExtractMetadata(
                {"type": "postgresql", "host": "h", "database": "scv"},
                use_cache=True,
            ).execute(str(salida))
        assert resultado.success and resultado.from_cache
        datos = json.loads(salida.read_text(encoding="utf-8"))
        assert all(c["classification"] for t in datos["tables"] for c in t["columns"])

    def test_sg_scan_lo_llena(self, cat):
        engine = mock.MagicMock(spec=Engine)
        with mock.patch(
            "scavengr.infrastructure.source.scan",
            return_value=ScanResult(catalog=cat, read_only=True),
        ):
            resultado = sg.scan(engine)
        assert resultado.tables[0].columns[1].classification.level == "ALTO"


def test_un_nombre_con_formula_no_se_ejecuta_en_el_informe(tmp_path):
    """La tabla nueva de la hoja Seguridad también pasa por CellGuard (N34)."""
    hostil = catalogo(
        tabla("public", "clientes", [col('=HYPERLINK("x")_email', "text")])
    )
    salida = tmp_path / "r.xlsx"
    resultado = GenerateReport(version="x").execute(hostil, str(salida))
    assert resultado.success, resultado.error_message
    hoja = openpyxl.load_workbook(salida)["Seguridad"]
    celdas = [c for fila in hoja.iter_rows() for c in fila if c.value]
    hostiles = [c for c in celdas if str(c.value).startswith("=")]
    assert hostiles  # el nombre está en la tabla de columnas sensibles…
    assert all(c.data_type == "s" for c in hostiles)  # …como texto, no fórmula
    assert any("como texto" in a for a in resultado.warnings)  # y se avisa
