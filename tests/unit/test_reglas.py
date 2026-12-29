"""Reglas de clasificación en YAML, formato ``scavengr.rules/v1`` (PR 2b).

Los paquetes incluidos (``base``, ``co-ley1581``, ``pci`` y ``gdpr``) reemplazan el
vocabulario que vivía en ``core/services.py``. El lector es el mismo que usarán las
reglas del usuario en el 2d, así que ya trata el YAML como entrada ajena: límite de
tamaño, ``safe_load``, sin alias ni claves repetidas, modelo estricto y términos que
el tokenizador puede producir.
"""

from __future__ import annotations

import textwrap
import tomllib
from importlib import resources
from pathlib import Path

import pytest

from scavengr.core.services import (
    DOCUMENTOS_LEGALES,
    FUENTES_LEGALES,
    SensitivityAnalyzerService,
)
from scavengr.rules import (
    BUILTIN_PACKAGES,
    RULES_SCHEMA,
    build_rules,
    builtin_package,
    default_rules,
    parse_rules,
    read_rules_file,
)
from scavengr.utils.exceptions import InputTooLarge, InvalidRules, ScavengrError

RAIZ = Path(__file__).resolve().parents[2]


def _yaml(texto: str) -> str:
    return textwrap.dedent(texto).lstrip()


EXTIENDE = "schema: scavengr.rules/v1\npackage: x\nextends:\n"

MINIMO = _yaml(
    """
    schema: scavengr.rules/v1
    package: prueba
    default_category: ninguna
    categories:
      ninguna:
        level: BAJO
        label: Sin indicios
        regulation: Ninguna
        retention: Según la política.
        observations: Revisa el contenido.
      secreto:
        level: ALTO
        label: Secreto de prueba
        regulation: Ninguna
        retention: Según la política.
        observations: Cuídalo.
        terms: [codigo nuclear, xyzzy]
    """
)


class TestPaquetesIncluidos:
    def test_los_cuatro_paquetes(self):
        assert BUILTIN_PACKAGES == ("base", "co-ley1581", "pci", "gdpr")
        for nombre in BUILTIN_PACKAGES:
            paquete = builtin_package(nombre)
            assert paquete.schema_ == RULES_SCHEMA == "scavengr.rules/v1"
            assert paquete.package == nombre

    def test_viajan_dentro_del_paquete(self):
        carpeta = resources.files("scavengr.rules") / "packages"
        nombres = {p.name for p in carpeta.iterdir() if p.name.endswith(".yaml")}
        assert nombres == {f"{n}.yaml" for n in BUILTIN_PACKAGES}

    def test_el_wheel_los_incluye(self):
        texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
        datos = tomllib.loads(texto)["tool"]["setuptools"]["package-data"]
        assert "rules/packages/*.yaml" in datos["scavengr"]
        dependencias = tomllib.loads(texto)["project"]["dependencies"]
        assert "PyYAML>=6.0,<7" in dependencias

    def test_categorias_y_niveles(self):
        reglas = default_rules()
        niveles = {nombre: c.level for nombre, c in reglas.categories.items()}
        assert niveles == {
            "sensible": "CRÍTICO",
            "pago": "CRÍTICO",
            "credencial": "ALTO",
            "financiero": "ALTO",
            "personal": "ALTO",
            "indirecto": "MEDIO",
            "publico": "MEDIO",
            "comercial": "MEDIO",
            "ninguna": "BAJO",
        }
        assert reglas.default_category == "ninguna"

    def test_cada_paquete_trae_lo_suyo(self):
        assert set(builtin_package("pci").categories) == {"pago"}
        assert set(builtin_package("co-ley1581").categories) == {
            "sensible",
            "personal",
            "financiero",
            "indirecto",
            "publico",
        }
        assert set(builtin_package("base").categories) == {
            "credencial",
            "comercial",
            "ninguna",
        }
        gdpr = builtin_package("gdpr")
        assert not gdpr.categories
        assert set(gdpr.extends) <= set(builtin_package("co-ley1581").categories)

    def test_sin_gdpr_quedan_solo_las_citas_colombianas(self):
        reglas = build_rules(
            [builtin_package(n) for n in ("base", "co-ley1581", "pci")]
        )
        sensible = reglas.categories["sensible"]
        assert "RGPD" not in sensible.regulation
        assert not any(s.startswith(("rgpd", "lopdgdd")) for s in sensible.sources)
        r = SensitivityAnalyzerService(rules=reglas).analyze_sensitivity("religion")
        assert r["nivel"] == "CRÍTICO" and "RGPD" not in r["normativa"]

    def test_documentos_y_fuentes_salen_de_los_paquetes(self):
        reglas = default_rules()
        assert set(DOCUMENTOS_LEGALES) == {
            "ley1581",
            "ley1266",
            "dec1377",
            "rgpd",
            "lopdgdd",
            "pci-dss",
        }
        assert len(FUENTES_LEGALES) == 15
        assert FUENTES_LEGALES["rgpd-art9"] == (
            "rgpd",
            "art. 9 (categorías especiales de datos)",
        )
        assert DOCUMENTOS_LEGALES["ley1581"]["consultado"] == "2026-12-13"
        assert set(reglas.documents) == set(DOCUMENTOS_LEGALES)


class TestCombinacion:
    def test_reglas_propias_en_el_servicio(self):
        reglas = build_rules([parse_rules(MINIMO)])
        svc = SensitivityAnalyzerService(rules=reglas)
        r = svc.analyze_sensitivity("CodigoNuclear")
        assert (r["nivel"], r["categoria"], r["termino"]) == (
            "ALTO",
            "Secreto de prueba",
            "codigo_nuclear",
        )
        assert svc.analyze_sensitivity("email")["nivel"] == "BAJO"

    def test_a_igual_nivel_gana_la_mayor_prioridad(self):
        otro = _yaml(
            """
            schema: scavengr.rules/v1
            package: otro
            categories:
              otro:
                level: ALTO
                priority: 50
                label: Otro
                regulation: Ninguna
                retention: Según la política.
                observations: Nada.
                terms: [plugh]
            """
        )
        svc = SensitivityAnalyzerService(
            rules=build_rules([parse_rules(MINIMO), parse_rules(otro)])
        )
        assert svc.analyze_sensitivity("xyzzy_plugh")["categoria"] == "Otro"
        assert svc.analyze_sensitivity("plugh_xyzzy")["categoria"] == "Otro"

    def test_a_igual_prioridad_gana_la_cargada_primero(self):
        otro = _yaml(
            """
            schema: scavengr.rules/v1
            package: otro
            categories:
              otro:
                level: ALTO
                label: Otro
                regulation: Ninguna
                retention: Según la política.
                observations: Nada.
                terms: [plugh]
            """
        )
        svc = SensitivityAnalyzerService(
            rules=build_rules([parse_rules(MINIMO), parse_rules(otro)])
        )
        assert (
            svc.analyze_sensitivity("plugh_xyzzy")["categoria"] == "Secreto de prueba"
        )

    def test_extension_de_una_categoria(self):
        extension = parse_rules(
            _yaml(
                """
                schema: scavengr.rules/v1
                package: extra
                extends:
                  secreto:
                    regulation: Norma extra
                    terms: [frobozz]
                """
            )
        )
        reglas = build_rules([parse_rules(MINIMO), extension])
        assert reglas.categories["secreto"].regulation == "Ninguna; Norma extra"
        svc = SensitivityAnalyzerService(rules=reglas)
        assert svc.analyze_sensitivity("frobozz")["nivel"] == "ALTO"

    @pytest.mark.parametrize(
        "extra, mensaje",
        [
            # la misma categoría en dos paquetes
            (
                MINIMO.replace("package: prueba", "package: copia").replace(
                    "default_category: ninguna\n", ""
                ),
                "ya la define prueba",
            ),
            # dos paquetes fijan la categoría por defecto
            (
                MINIMO.replace("package: prueba", "package: copia")
                .replace("  secreto:", "  secreto2:")
                .replace("  ninguna:", "  ninguna2:")
                .replace("[codigo nuclear, xyzzy]", "[abc]"),
                "default_category",
            ),
            (
                EXTIENDE + "  fantasma: {terms: [abc]}\n",
                "fantasma",
            ),
            (
                EXTIENDE + "  ninguna: {terms: [xyzzy]}\n",
                "xyzzy",
            ),
            (
                EXTIENDE + "  secreto: {sources: [art-99]}\n",
                "art-99",
            ),
        ],
        ids=[
            "categoria-repetida",
            "dos-por-defecto",
            "extiende-desconocida",
            "termino-repetido",
            "fuente-desconocida",
        ],
    )
    def test_combinaciones_invalidas(self, extra, mensaje):
        with pytest.raises(InvalidRules, match=mensaje):
            build_rules([parse_rules(MINIMO), parse_rules(extra)])

    def test_sin_categoria_por_defecto(self):
        sin = MINIMO.replace("default_category: ninguna\n", "")
        with pytest.raises(InvalidRules, match="default_category"):
            build_rules([parse_rules(sin)])


class TestEntradaAjena:
    def test_invalid_rules_es_de_scavengr(self):
        assert issubclass(InvalidRules, ScavengrError)
        assert issubclass(InvalidRules, ValueError)

    @pytest.mark.parametrize(
        "texto, mensaje",
        [
            ("schema: [", "línea"),  # sintaxis, con línea y columna
            ("- solo\n- una lista\n", "mapa"),
            ("schema: scavengr.rules/v2\npackage: x\n", "scavengr.rules/v1"),
            (MINIMO + "desconocida: 1\n", "desconocida"),
            (MINIMO.replace("level: ALTO", "level: ALTISIMO"), "level"),
            (MINIMO.replace("[codigo nuclear, xyzzy]", "[Codigo]"), "Codigo"),
            (MINIMO.replace("[codigo nuclear, xyzzy]", "[dirección]"), "dirección"),
            (MINIMO.replace("[codigo nuclear, xyzzy]", "['a  b']"), "a  b"),
            (MINIMO.replace("[codigo nuclear, xyzzy]", "[xyzzy, xyzzy]"), "xyzzy"),
        ],
    )
    def test_rechaza_con_un_mensaje_claro(self, texto, mensaje):
        with pytest.raises(InvalidRules, match=mensaje):
            parse_rules(texto, source="reglas.yaml")

    def test_sin_alias_ni_anclas(self):
        """Los alias multiplican el trabajo de validar (bomba de YAML)."""
        bomba = _yaml(
            """
            schema: scavengr.rules/v1
            package: bomba
            a: &a [x, x, x, x, x, x, x, x, x]
            b: &b [*a, *a, *a, *a, *a, *a, *a, *a, *a]
            c: [*b, *b, *b, *b, *b, *b, *b, *b, *b]
            """
        )
        with pytest.raises(InvalidRules, match="alias"):
            parse_rules(bomba)

    def test_sin_claves_repetidas(self):
        """PyYAML se queda con la última en silencio; aquí es un error."""
        with pytest.raises(InvalidRules, match="package"):
            parse_rules(MINIMO + "package: otra\n")

    def test_sin_etiquetas_de_python(self):
        texto = MINIMO + "x: !!python/object/apply:os.system ['echo hola']\n"
        with pytest.raises(InvalidRules):
            parse_rules(texto)

    def test_limite_de_tamano(self, tmp_path):
        ruta = tmp_path / "grande.yaml"
        ruta.write_text(MINIMO + "#" * 2048 + "\n", encoding="utf-8")
        with pytest.raises(InputTooLarge):
            read_rules_file(str(ruta), max_bytes=1024)
        assert read_rules_file(str(ruta)).package == "prueba"

    def test_el_error_dice_el_archivo(self, tmp_path):
        ruta = tmp_path / "mias.yaml"
        ruta.write_text("schema: [", encoding="utf-8")
        with pytest.raises(InvalidRules, match="mias.yaml"):
            read_rules_file(str(ruta))
