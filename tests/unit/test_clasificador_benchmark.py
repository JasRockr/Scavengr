"""Clasificador de sensibilidad: benchmark v2 con trinquete [C5] y etiquetas legales.

El benchmark está en ``tests/benchmark/`` (protocolo en su README): 1348 columnas
sintéticas etiquetadas por lo que contienen, separadas por concepto en desarrollo y
prueba. Las métricas solo pueden subir: bajar un valor del trinquete exige
justificarlo en el PR.

Las etiquetas citan solo lo verificado en el texto oficial (13 dic 2026):

- Ley 1581 de 2012: art. 3, lit. c (dato personal); art. 4, lit. c (principio de
  libertad); art. 5 (datos sensibles); art. 6 (tratamiento de datos sensibles). No
  define dato público, semiprivado ni privado.
- Ley 1266 de 2008, art. 3: lit. f, g y h (dato público, semiprivado, privado); el
  lit. g pone el dato financiero y crediticio como semiprivado.
- Decreto 1377 de 2013, art. 3, num. 2: son datos públicos, entre otros, el estado
  civil y la profesión u oficio (PDF del decreto aportado por el autor).
- RGPD: art. 4, punto 1 (datos personales); art. 9 (categorías especiales).
- España: la LOPD 15/1999 está derogada; la LOPDGDD 3/2018 trata las categorías
  especiales en su art. 9.
"""

import csv
import re
from pathlib import Path

import pytest

from scavengr.core.services import SensitivityAnalyzerService
from tests.benchmark import generar, metricas

AUDITORIA = Path(__file__).resolve().parents[1] / "benchmark" / "auditoria.csv"
ORDEN = metricas.ORDEN

# Trinquete: lo medido con el motor del PR 2c (tokenizador, tabla como señal y
# vocabulario ampliado; 30 dic 2026), redondeado hacia abajo. Recall y precisiones
# solo pueden subir; los falsos positivos, solo bajar.
TRINQUETE = {
    "test": {
        "recall": 0.887,
        "precision_alto": 0.954,
        "precision_critico": 0.939,
        "falsos_positivos": 0.052,
    },
    "todo": {
        "recall": 0.958,
        "precision_alto": 0.971,
        "precision_critico": 0.983,
        "falsos_positivos": 0.026,
    },
}
# Puerta de la Fase 2 (CLAUDE.md), sobre el conjunto de prueba.
PUERTA_RECALL = 0.90
PUERTA_PRECISION = 0.85


@pytest.fixture(scope="module")
def svc():
    return SensitivityAnalyzerService()


@pytest.fixture(scope="module")
def filas():
    return metricas.leer()


@pytest.fixture(scope="module")
def medidas(filas):
    return metricas.por_particion(filas, metricas.clasificador_actual())


def _nivel(svc, nombre):
    return svc.analyze_sensitivity(nombre)["nivel"]


class TestBenchmark:
    def test_el_csv_esta_al_dia_con_los_conceptos(self):
        texto = metricas.BENCHMARK.read_text(encoding="utf-8")
        assert texto == generar.como_csv(generar.generar()), (
            "Corre python -m tests.benchmark.generar"
        )

    def test_tamano_y_niveles(self, filas):
        assert 1000 <= len(filas) <= 1500
        por_nivel = {n: sum(f["level"] == n for f in filas) for n in ORDEN}
        for nivel, n in por_nivel.items():
            assert n >= 0.1 * len(filas), (nivel, n)

    def test_una_etiqueta_por_columna(self, filas):
        claves = [(f["table_name"], f["column_name"].lower()) for f in filas]
        assert len(claves) == len(set(claves))

    def test_desarrollo_y_prueba_por_concepto(self, filas):
        lado = {}
        for f in filas:
            assert lado.setdefault(f["concept"], f["split"]) == f["split"], f
        for nivel in ORDEN:
            del_nivel = [f for f in filas if f["level"] == nivel]
            dev = sum(f["split"] == "dev" for f in del_nivel)
            assert 0.55 <= dev / len(del_nivel) <= 0.85, (nivel, dev, len(del_nivel))

    def test_conserva_los_nombres_de_la_auditoria(self, filas):
        with AUDITORIA.open(encoding="utf-8") as f:
            viejos = list(csv.DictReader(f))
        assert len(viejos) == 65
        nuevos = {}
        for fila in filas:
            nuevos.setdefault(fila["column_name"], set()).add(fila["level"])
        for viejo in viejos:
            nombre = viejo["column_name"]
            assert nombre in nuevos, nombre
            esperado = viejo["expected_max_level"] or viejo["expected_min_level"]
            assert esperado in nuevos[nombre], (nombre, nuevos[nombre])

    def test_etiquetas_validas(self, filas):
        for f in filas:
            assert f["level"] in ORDEN and f["split"] in ("dev", "test"), f
            assert f["context"] in ("nombre", "tabla"), f


@pytest.mark.parametrize("conjunto", ["test", "todo"])
def test_trinquete(medidas, conjunto):
    m, piso = medidas[conjunto], TRINQUETE[conjunto]
    assert m.recall >= piso["recall"], m.recall
    assert m.precision("ALTO") >= piso["precision_alto"], m.precision("ALTO")
    assert m.precision("CRÍTICO") >= piso["precision_critico"], m.precision("CRÍTICO")
    assert m.tasa_falsos_positivos <= piso["falsos_positivos"], m.tasa_falsos_positivos


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Puerta de la Fase 2: el recall de prueba está en 88,7 % tras el 2c; al "
        "pasar, quita el xfail"
    ),
)
def test_puerta_de_la_fase_2(medidas):
    m = medidas["test"]
    assert m.recall >= PUERTA_RECALL
    assert m.precision("ALTO") >= PUERTA_PRECISION
    assert m.precision("CRÍTICO") >= PUERTA_PRECISION


@pytest.mark.parametrize(
    "nombre",
    [
        "email",
        "correo",
        "telefono",
        "celular",
        "nombre",
        "nombres",
        "apellido",
        "apellidos",
        "direccion",
        "documento",
        "numero_documento",
        "identificacion",
        "salario",
        "sueldo",
    ],
)
def test_terminos_de_la_auditoria_son_al_menos_alto(svc, nombre):
    assert ORDEN[_nivel(svc, nombre)] >= ORDEN["ALTO"]


@pytest.mark.parametrize(
    "nombre", ["tarjeta_credito", "numero_tarjeta", "cvv", "TarjetaCredito"]
)
def test_tarjetas_y_cvv_son_criticos(svc, nombre):
    assert _nivel(svc, nombre) == "CRÍTICO"


@pytest.mark.parametrize(
    "nombre",
    ["fe", "genero_producto", "ips_count", "pass_through", "pin_code_producto"],
)
def test_sin_falsos_positivos(svc, nombre):
    assert _nivel(svc, nombre) == "BAJO"


@pytest.mark.parametrize(
    "nombre, nivel",
    [
        ("CorreoElectronico", "ALTO"),
        ("NumeroDocumento", "ALTO"),
        ("PasswordHash", "ALTO"),
        ("fechaNacimiento", "ALTO"),
        ("dirección", "ALTO"),  # con tilde
        ("contraseña", "ALTO"),
        ("IPAddress", "MEDIO"),
    ],
)
def test_separa_camelcase_y_normaliza_tildes(svc, nombre, nivel):
    assert _nivel(svc, nombre) == nivel


@pytest.mark.parametrize(
    "nombre, nivel",
    [
        ("direccion_ip", "MEDIO"),  # no es la dirección de residencia
        ("tipo_documento", "MEDIO"),  # no es el número
        ("identidad_genero", "CRÍTICO"),
    ],
)
def test_el_termino_mas_largo_manda(svc, nombre, nivel):
    assert _nivel(svc, nombre) == nivel


@pytest.mark.parametrize(
    "nombre, nivel", [("saldo", "ALTO"), ("saldo_inventario", "BAJO")]
)
def test_saldo_de_una_persona_y_no_de_inventario(svc, nombre, nivel):
    assert _nivel(svc, nombre) == nivel


def test_explica_por_que_descarta_una_coincidencia(svc):
    """Nada en silencio: si un término coincide pero el contexto lo descarta, lo
    dice."""
    resultado = svc.analyze_sensitivity("genero_producto")
    assert resultado["nivel"] == "BAJO"
    assert (
        "genero" in resultado["observaciones"]
        and "producto" in resultado["observaciones"]
    )


def test_dice_que_termino_coincidio(svc):
    assert svc.analyze_sensitivity("numero_documento")["termino"] == "numero_documento"
    assert svc.analyze_sensitivity("documento")["termino"] == "documento"
    assert svc.analyze_sensitivity("cantidad")["termino"] == ""


MUESTRA = [
    "religion",
    "huella",
    "tarjeta_credito",
    "password",
    "salario",
    "email",
    "edad",
    "margen",
    "cantidad",
    "estado_civil",
]


@pytest.fixture(scope="module")
def resultados():
    svc = SensitivityAnalyzerService()
    return {n: svc.analyze_sensitivity(n) for n in MUESTRA}


class TestEtiquetasLegales:
    """Solo citas verificadas; nada de "privado/semiprivado" atribuido a la Ley 1581."""

    def test_claves_del_resultado(self, resultados):
        for r in resultados.values():
            assert {
                "nivel",
                "categoria",
                "normativa",
                "retencion",
                "observaciones",
                "termino",
                "fuentes",
            } <= set(r)

    def test_ninguna_etiqueta_atribuye_privado_o_semiprivado_a_la_1581(
        self, resultados
    ):
        for nombre, r in resultados.items():
            texto = f"{r['categoria']} {r['normativa']}"
            if re.search(r"(?i)\b(semi)?privad", texto):
                assert "1266" in texto, (nombre, texto)

    def test_el_art_6_solo_para_el_tratamiento_de_datos_sensibles(self, resultados):
        for nombre, r in resultados.items():
            texto = f"{r['categoria']} {r['normativa']} {r['observaciones']}"
            if re.search(r"(?i)art(\.|ículo)?\s*6\b", texto):
                assert r["nivel"] == "CRÍTICO" and "art. 5" in r["categoria"], (
                    nombre,
                    texto,
                )

    def test_sin_la_lopd_derogada(self, resultados):
        for r in resultados.values():
            assert not re.search(
                r"\bLOPD\b(?!GDD)", f"{r['normativa']} {r['categoria']}"
            )

    def test_sin_plazos_de_retencion_inventados(self, resultados):
        for r in resultados.values():
            assert not re.search(r"\d+\s*años", r["retencion"])

    def test_citas_correctas_por_categoria(self, resultados):
        assert "Ley 1581 de 2012, art. 5" in resultados["religion"]["categoria"]
        assert "RGPD art. 9" in resultados["religion"]["normativa"]
        assert "LOPDGDD" in resultados["religion"]["normativa"]
        assert "PCI DSS" in resultados["tarjeta_credito"]["categoria"]
        assert "Ley 1581 de 2012, art. 3, lit. c" in resultados["email"]["categoria"]
        assert "Ley 1266 de 2008, art. 3, lit. g" in resultados["salario"]["normativa"]

    def test_estado_civil_y_profesion_son_datos_publicos(self):
        """Decreto 1377 de 2013, art. 3, num. 2: no son datos privados de nivel ALTO."""
        svc = SensitivityAnalyzerService()
        for nombre in ("estado_civil", "EstadoCivil", "profesion", "oficio"):
            r = svc.analyze_sensitivity(nombre)
            assert r["nivel"] == "MEDIO", nombre
            assert (
                r["categoria"] == "Dato público (Decreto 1377 de 2013, art. 3, num. 2)"
            )

    def test_es_una_sugerencia_no_un_dictamen(self, resultados):
        for r in resultados.values():
            assert "no reemplaza" in r["observaciones"]


class TestFuentes:
    """Cada cita del código está registrada, con su huella, en docs/legal/fuentes.md."""

    FUENTES_MD = Path(__file__).resolve().parents[2] / "docs" / "legal" / "fuentes.md"

    def test_cada_fuente_citada_existe(self, resultados):
        from scavengr.core.services import DOCUMENTOS_LEGALES, FUENTES_LEGALES

        for nombre, r in resultados.items():
            for fuente in r["fuentes"].split():
                assert fuente in FUENTES_LEGALES, (nombre, fuente)
                assert FUENTES_LEGALES[fuente][0] in DOCUMENTOS_LEGALES

    def test_las_categorias_legales_tienen_fuentes(self, resultados):
        for nombre in (
            "religion",
            "email",
            "salario",
            "edad",
            "estado_civil",
            "tarjeta_credito",
        ):
            assert resultados[nombre]["fuentes"], nombre

    def test_documentacion_con_huella_de_cada_documento(self):
        from scavengr.core.services import DOCUMENTOS_LEGALES, FUENTES_LEGALES

        texto = self.FUENTES_MD.read_text(encoding="utf-8")
        for clave, doc in DOCUMENTOS_LEGALES.items():
            assert f"`{clave}`" in texto, clave
            if doc["sha256"]:
                assert doc["sha256"] in texto, clave
            else:
                assert "no verificado" in texto.lower()
        for fuente in FUENTES_LEGALES:
            assert f"`{fuente}`" in texto, fuente
