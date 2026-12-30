"""Motor de clasificación del PR 2c: tokenizador, tabla como señal, confianza y
explicación [C5].

Los casos salen del protocolo del benchmark (``tests/benchmark/README.md``) y de los
fallos del conjunto de desarrollo; ninguno es una fila del conjunto de prueba.
"""

from __future__ import annotations

import textwrap
import time

import pytest

from scavengr.core.services import SensitivityAnalyzerService
from scavengr.rules import build_rules, default_rules, parse_rules
from scavengr.rules.engine import Classification, Classifier, confidence_label
from scavengr.rules.tokens import MAX_CACHE, Normalizador, partir
from scavengr.utils.exceptions import InvalidRules


@pytest.fixture(scope="module")
def svc():
    return SensitivityAnalyzerService()


def _nivel(svc, columna, tabla=None):
    return svc.classify(columna, tabla).level


class TestPartir:
    @pytest.mark.parametrize(
        "nombre, palabras",
        [
            ("NumeroDocumento", ["numero", "documento"]),
            ("numero_documento", ["numero", "documento"]),
            ("IPAddress", ["ip", "address"]),
            ("dirección_IP", ["direccion", "ip"]),
            ("codigoCie10", ["codigo", "cie", "10"]),
            ("FECHA_NAC", ["fecha", "nac"]),
        ],
    )
    def test_separa_estilos(self, nombre, palabras):
        assert partir(nombre) == palabras


class TestNormalizador:
    @pytest.fixture
    def norm(self):
        vocabulario = {"fecha", "nacimiento", "numero", "documento", "ingreso"}
        vocabulario |= {"indigena", "surgery", "cirugia", "nombre", "token"}
        return Normalizador(vocabulario, {"nro": "numero", "doc": "documento"})

    def _textos(self, norm, nombre, tabla=None):
        palabras, notas = norm.normalizar(partir(nombre), tabla)
        return [p.texto for p in palabras], notas

    def test_conectores(self, norm):
        textos, notas = self._textos(norm, "fecha_de_nacimiento")
        assert textos == ["fecha", "nacimiento"]
        assert any("conectores" in n for n in notas)

    def test_abreviaturas(self, norm):
        assert self._textos(norm, "nro_doc")[0] == ["numero", "documento"]

    def test_singular_y_plural_en_ies(self, norm):
        assert self._textos(norm, "ingresos")[0] == ["ingreso"]
        assert self._textos(norm, "surgeries")[0] == ["surgery"]

    @pytest.mark.parametrize(
        "nombre, textos",
        [
            ("fechanacimiento", ["fecha", "nacimiento"]),
            ("numdocumento", ["numero", "documento"]),  # abreviatura pegada
            ("ingresosmensuales", ["ingreso", "mensuales"]),  # una parte desconocida
            ("puebloindigena", ["pueblo", "indigena"]),
        ],
    )
    def test_palabras_juntas(self, norm, nombre, textos):
        norm2 = Normalizador(
            {"fecha", "nacimiento", "numero", "documento", "ingreso", "indigena"},
            {"num": "numero"},
        )
        assert self._textos(norm2, nombre)[0] == textos

    @pytest.mark.parametrize(
        "nombre",
        [
            "pronombre",  # la parte desconocida tiene menos de cuatro letras
            "tokenizer",  # la conocida tiene menos de seis
            "pandemia",
        ],
    )
    def test_no_parte_de_mas(self, norm, nombre):
        assert self._textos(norm, nombre)[0] == [nombre]

    def test_prefijo_de_tabla(self, norm):
        textos, notas = self._textos(norm, "cli_nombre", "clientes")
        assert textos == ["nombre"]
        assert any("prefijo" in n for n in notas)
        # sin tabla, o si no es un prefijo de la tabla, se queda
        assert self._textos(norm, "cli_nombre")[0] == ["cli", "nombre"]
        assert self._textos(norm, "xyz_nombre", "clientes")[0] == ["xyz", "nombre"]

    def test_cache_acotada(self, norm):
        for i in range(MAX_CACHE + 10):
            norm.normalizar([f"w{i}"])
        assert len(norm._cache) <= MAX_CACHE


class TestMotor:
    @pytest.mark.parametrize(
        "columna, tabla, nivel",
        [
            ("nombre", "clientes", "ALTO"),
            ("nombre", "productos", "BAJO"),  # la tabla no es de personas
            ("telefono", "sucursales", "BAJO"),
            ("nombre", "clientes_empresa", "ALTO"),  # gana la tabla de personas
            ("password", "servidores", "ALTO"),  # credencial: no depende de la tabla
            ("cli_nombre", "clientes", "ALTO"),
            ("nro_doc", "afiliados", "ALTO"),
            ("NumeroTarjetaIdentidad", "afiliados", "ALTO"),  # no es de pago
            ("numero_tarjeta", "pagos", "CRÍTICO"),
            ("palabra_clave", "productos", "BAJO"),  # no es una credencial
            ("huella_carbono", "indicadores", "BAJO"),
            ("fecha_ingreso_empresa", "nomina", "MEDIO"),  # «empresa» es del término
            ("genero_producto", None, "BAJO"),
        ],
    )
    def test_niveles(self, svc, columna, tabla, nivel):
        assert _nivel(svc, columna, tabla) == nivel

    def test_sin_tabla_no_hay_contexto_de_tabla(self, svc):
        assert _nivel(svc, "nombre") == "ALTO"

    def test_la_coincidencia_mas_larga_manda_aunque_se_solapen(self):
        texto = textwrap.dedent(
            """
            schema: scavengr.rules/v1
            package: p
            default_category: ninguna
            categories:
              ninguna:
                level: BAJO
                label: Nada
                regulation: Ninguna
                retention: R
                observations: O
              alto:
                level: ALTO
                label: Alto
                regulation: Ninguna
                retention: R
                observations: O
                terms: [aaa bbb ccc]
              critico:
                level: CRÍTICO
                label: Crítico
                regulation: Ninguna
                retention: R
                observations: O
                terms: [xxx aaa]
            """
        )
        c = Classifier(build_rules([parse_rules(texto)]))
        assert c.classify("xxx_aaa_bbb_ccc").level == "ALTO"
        assert c.classify("xxx_aaa").level == "CRÍTICO"


class TestConfianzaYExplicacion:
    def test_etiquetas(self):
        assert confidence_label(0.8) == "alta"
        assert confidence_label(0.79) == "media"
        assert confidence_label(0.5) == "media"
        assert confidence_label(0.49) == "baja"

    def test_coincidencia_directa_en_tabla_de_personas(self, svc):
        c = svc.classify("fecha_nacimiento", "clientes")
        assert isinstance(c, Classification)
        assert c.confidence >= 0.95 and c.confidence_label == "alta"
        assert "fecha nacimiento" in c.explanation
        assert "co-ley1581" in c.explanation

    def test_lo_interpretado_baja_la_confianza(self, svc):
        directa = svc.classify("fecha_nacimiento", "clientes").confidence
        abreviada = svc.classify("fec_nac", "clientes")
        assert abreviada.confidence < directa
        assert "abreviatura" in abreviada.explanation

    def test_cobertura_parcial(self, svc):
        completa = svc.classify("salario", "empleados").confidence
        parcial = svc.classify("salario_ajustado_anual", "empleados").confidence
        assert parcial < completa

    def test_nombre_opaco_confianza_baja(self, svc):
        c = svc.classify("c1", "tabla_x")
        assert c.level == "BAJO" and c.confidence_label == "baja"
        assert "Ningún término" in c.explanation

    def test_descarte_explicado(self, svc):
        por_tabla = svc.classify("nombre", "productos")
        assert "productos" in por_tabla.explanation
        assert "productos" in por_tabla.observations
        por_columna = svc.classify("genero_producto")
        assert "producto" in por_columna.explanation

    def test_diccionario_con_confianza(self, svc):
        r = svc.analyze_sensitivity("email", table_name="clientes")
        assert r["nivel"] == "ALTO"
        assert float(r["confianza"]) >= 0.8 and r["confianza_etiqueta"] == "alta"
        assert r["explicacion"].startswith("Coincide con «email»")

    def test_rendimiento(self, svc):
        """100 000 columnas en segundos, no en minutos (Fase 4: carga de 100 000)."""
        nombres = [(f"col_{i % 500}_nombre", f"tabla_{i % 50}") for i in range(20_000)]
        inicio = time.perf_counter()
        for columna, tabla in nombres:
            svc.classify(columna, tabla)
        assert time.perf_counter() - inicio < 5  # ~0,1 s en local


class TestFormato:
    BASE = textwrap.dedent(
        """
        schema: scavengr.rules/v1
        package: p
        default_category: ninguna
        categories:
          ninguna:
            level: BAJO
            label: Nada
            regulation: Ninguna
            retention: R
            observations: O
        """
    )

    def test_campos_nuevos_en_los_paquetes(self):
        reglas = default_rules()
        assert reglas.abbreviations["nro"] == "numero"
        assert "producto" in reglas.non_personal_tables
        assert "cliente" in reglas.person_tables
        assert reglas.categories["credencial"].about_person is False
        assert reglas.categories["personal"].about_person is True

    def test_un_termino_no_puede_usar_una_abreviatura(self):
        texto = (
            self.BASE
            + textwrap.indent(
                textwrap.dedent(
                    """
                otra:
                  level: ALTO
                  label: Otra
                  regulation: Ninguna
                  retention: R
                  observations: O
                  terms: [nro cuenta]
                """
                ),
                "  ",
            )
            + "abbreviations: {nro: numero}\n"
        )
        with pytest.raises(InvalidRules, match="nro"):
            build_rules([parse_rules(texto)])

    def test_tabla_en_las_dos_listas(self):
        texto = self.BASE + "non_personal_tables: [x]\nperson_tables: [x]\n"
        with pytest.raises(InvalidRules, match="x"):
            build_rules([parse_rules(texto)])

    @pytest.mark.parametrize(
        "abreviaturas",
        ["{Nro: numero}", "{nro: Numero}", "{nro: nro x}", "{'n o': numero}"],
    )
    def test_abreviaturas_invalidas(self, abreviaturas):
        with pytest.raises(InvalidRules):
            parse_rules(self.BASE + f"abbreviations: {abreviaturas}\n")
