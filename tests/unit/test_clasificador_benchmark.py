"""[C5 parcial] Clasificador de sensibilidad: benchmark con trinquete y etiquetas
legales.

El benchmark (`tests/lab/sensitivity_benchmark.csv`) tiene 55 nombres de columna con
datos
personales y 10 que no lo son. El recall solo puede subir: bajar `RECALL_MIN` o subir
`FP_MAX` exige justificarlo en el PR.

Las etiquetas citan solo lo verificado en el texto oficial (13 dic 2026):
- Ley 1581 de 2012: art. 3 lit. c (dato personal), art. 4 lit. c (principio de
  libertad),
  art. 5 (datos sensibles), art. 6 (tratamiento de datos sensibles). No define dato
  público, semiprivado ni privado.
- Ley 1266 de 2008, art. 3: lit. f, g y h (dato público, semiprivado, privado); el lit.
  g
  pone el dato financiero y crediticio como semiprivado.
- Decreto 1377 de 2013, art. 3 num. 2: son datos públicos, entre otros, el estado civil
  y
  la profesión u oficio (PDF del decreto aportado por el autor).
- RGPD: art. 4 punto 1 (datos personales), art. 9 (categorías especiales).
- España: la LOPD 15/1999 está derogada; la LOPDGDD 3/2018 trata las categorías
  especiales en su art. 9.
"""

import csv
import re
from pathlib import Path

import pytest

from scavengr.core.services import SensitivityAnalyzerService

BENCHMARK = Path(__file__).resolve().parents[1] / "lab" / "sensitivity_benchmark.csv"
ORDEN = {"BAJO": 0, "MEDIO": 1, "ALTO": 2, "CRÍTICO": 3}

# Trinquete: valores medidos tras el arreglo. Solo pueden mejorar.
RECALL_MIN = 55  # de 55 (antes: 15)
FP_MAX = 0  # de 10 (antes: 5)


@pytest.fixture(scope="module")
def svc():
    return SensitivityAnalyzerService()


def _nivel(svc, nombre):
    return svc.analyze_sensitivity(nombre)["nivel"]


def _benchmark():
    with BENCHMARK.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_trinquete_del_benchmark(svc):
    filas = _benchmark()
    sensibles = [f for f in filas if not f["expected_max_level"]]
    controles = [f for f in filas if f["expected_max_level"]]
    aciertos = [
        f
        for f in sensibles
        if ORDEN[_nivel(svc, f["column_name"])] >= ORDEN[f["expected_min_level"]]
    ]
    falsos = [
        f
        for f in controles
        if ORDEN[_nivel(svc, f["column_name"])] > ORDEN[f["expected_max_level"]]
    ]

    fallos = sorted(
        set(f["column_name"] for f in sensibles)
        - set(f["column_name"] for f in aciertos)
    )
    assert (len(sensibles), len(controles)) == (55, 10)
    assert len(aciertos) >= RECALL_MIN, fallos
    assert len(falsos) <= FP_MAX, [f["column_name"] for f in falsos]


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
    assert svc.analyze_sensitivity("numero_documento")["termino"] == "documento"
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
