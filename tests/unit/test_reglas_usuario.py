"""Reglas de clasificación del usuario (PR 2d) [C5].

Decisiones del autor (D5, D8 y 30 dic 2026):

- Un archivo de reglas propio usa el formato ``scavengr.rules/v1`` y se carga después
  de los paquetes incluidos: suma categorías, términos, abreviaturas, contexto y
  tablas, y quita términos con ``remove_terms`` (error si el término no existe).
- Se pasa con ``rules=`` en Python, ``--rules ARCHIVO`` (repetible) en ``extract``,
  ``dictionary`` y ``report``, o ``SCAVENGR_RULES`` en el ``.env``, separado por
  comas. ``--rules`` reemplaza a ``SCAVENGR_RULES``.
- Las expresiones regulares (``patterns``) solo corren con google-re2, en tiempo
  lineal: sin RE2, un error claro; nunca ``re`` de Python.
- Los errores dicen el archivo y la línea, nunca un traceback.
"""

from __future__ import annotations

import json
import logging
import os
import textwrap

import pytest

import scavengr as sg
from scavengr import cli
from scavengr.core.services import SensitivityAnalyzerService
from scavengr.rules import load_rules, parse_rules
from scavengr.utils.exceptions import InvalidRules
from tests.unit.fuente_falsa import catalogo, col, fuente, tabla

openpyxl = pytest.importorskip("openpyxl")


def _yaml(texto: str) -> str:
    return textwrap.dedent(texto).lstrip()


PROPIAS = _yaml(
    """
    schema: scavengr.rules/v1
    package: mi-empresa
    description: Reglas de prueba
    categories:
      secreto_industrial:
        level: ALTO
        priority: 10
        about_person: false
        label: Secreto industrial
        regulation: Política interna de confidencialidad
        retention: Según la política de la organización.
        observations: Restringe el acceso.
        terms: [formula receta, receta maestra]
    extends:
      credencial:
        remove_terms: [clave]
      personal:
        terms: [legajo]
    abbreviations:
      lgj: legajo
    """
)


@pytest.fixture
def propias(tmp_path):
    ruta = tmp_path / "propias.yaml"
    ruta.write_text(PROPIAS, encoding="utf-8")
    return ruta


def _nivel(reglas, columna, tabla=None):
    return SensitivityAnalyzerService(rules=reglas).classify(columna, tabla).level


class TestFormato:
    def test_suma_y_quita(self, propias):
        reglas = load_rules([propias])
        assert reglas.packages[-1] == "mi-empresa"
        assert _nivel(reglas, "receta_maestra", "productos") == "ALTO"
        assert _nivel(reglas, "legajo", "empleados") == "ALTO"
        assert _nivel(reglas, "lgj", "empleados") == "ALTO"  # abreviatura nueva
        # «clave» ya no es una credencial; «password» sí
        assert _nivel(reglas, "clave", "productos") == "BAJO"
        assert _nivel(reglas, "password", "usuarios") == "ALTO"
        # sin las reglas propias, como siempre
        assert _nivel(None, "clave", "productos") == "ALTO"

    def test_quitar_un_termino_que_no_existe_es_un_error(self, tmp_path):
        ruta = tmp_path / "r.yaml"
        ruta.write_text(
            PROPIAS.replace("remove_terms: [clave]", "remove_terms: [clavex]"),
            encoding="utf-8",
        )
        with pytest.raises(InvalidRules, match="clavex"):
            load_rules([ruta])

    def test_el_paquete_de_la_clasificacion(self, propias):
        c = SensitivityAnalyzerService(rules=load_rules([propias])).classify(
            "receta_maestra", "productos"
        )
        assert c.package == "mi-empresa"
        assert "mi-empresa" in c.explanation

    def test_la_explicacion_dice_que_paquete_trajo_el_termino(self, propias):
        svc = SensitivityAnalyzerService(rules=load_rules([propias]))
        assert "paquete mi-empresa" in svc.classify("legajo", "empleados").explanation
        assert "paquete co-ley1581" in svc.classify("email", "clientes").explanation

    def test_un_termino_quitado_se_explica(self, propias):
        c = SensitivityAnalyzerService(rules=load_rules([propias])).classify(
            "clave", "productos"
        )
        assert "«clave» no cuenta: el paquete mi-empresa lo quitó" in c.explanation

    def test_el_error_dice_la_linea(self, tmp_path):
        ruta = tmp_path / "malo.yaml"
        ruta.write_text(PROPIAS.replace("level: ALTO", "level: ALTISIMO"), "utf-8")
        with pytest.raises(InvalidRules) as error:
            load_rules([ruta])
        linea = PROPIAS.splitlines().index("    level: ALTO") + 1
        assert "malo.yaml" in str(error.value)
        assert f"línea {linea}" in str(error.value)

    def test_archivo_que_no_existe(self, tmp_path):
        with pytest.raises(sg.FileNotFoundError):
            load_rules([tmp_path / "no.yaml"])

    def test_invalid_rules_en_la_fachada(self):
        assert sg.InvalidRules is InvalidRules


class TestExpresiones:
    PATRON = _yaml(
        """
        schema: scavengr.rules/v1
        package: patrones
        extends:
          personal:
            patterns: ['^cod_emp_\\d+$']
        """
    )

    def test_con_re2(self, tmp_path):
        pytest.importorskip("re2")
        ruta = tmp_path / "p.yaml"
        ruta.write_text(self.PATRON, encoding="utf-8")
        reglas = load_rules([ruta])
        c = SensitivityAnalyzerService(rules=reglas).classify("cod_emp_123", "x")
        assert c.level == "ALTO"
        assert "expresión" in c.explanation and "patrones" in c.explanation
        assert _nivel(reglas, "cod_emp_x", "x") == "BAJO"

    def test_sin_re2_un_error_claro(self, tmp_path, monkeypatch):
        import builtins

        importar = builtins.__import__

        def sin_re2(nombre, *args, **kwargs):
            if nombre == "re2":
                raise ImportError("no re2")
            return importar(nombre, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", sin_re2)
        ruta = tmp_path / "p.yaml"
        ruta.write_text(self.PATRON, encoding="utf-8")
        with pytest.raises(InvalidRules, match=r"scavengr\[re2\]"):
            load_rules([ruta])

    @pytest.mark.parametrize(
        "patron, mensaje",
        [
            ("(a)\\1", "patrón"),  # retrorreferencia: RE2 no la admite
            ("(?=a)b", "patrón"),  # lookahead
            ("a" * 300, "200"),  # demasiado largo
        ],
        ids=["retrorreferencia", "lookahead", "largo"],
    )
    def test_patrones_rechazados(self, tmp_path, patron, mensaje, capfd):
        pytest.importorskip("re2")
        ruta = tmp_path / "p.yaml"
        ruta.write_text(
            self.PATRON.replace("'^cod_emp_\\d+$'", json.dumps(patron)),
            encoding="utf-8",
        )
        with pytest.raises(InvalidRules, match=mensaje):
            load_rules([ruta])
        # RE2 no escribe nada por su cuenta en la consola
        assert capfd.readouterr().err == ""

    def test_demasiados_patrones(self, tmp_path):
        pytest.importorskip("re2")
        lista = json.dumps([f"^x{i}$" for i in range(101)])
        ruta = tmp_path / "p.yaml"
        ruta.write_text(
            self.PATRON.replace("['^cod_emp_\\d+$']", lista), encoding="utf-8"
        )
        with pytest.raises(InvalidRules, match="100"):
            load_rules([ruta])

    def test_los_paquetes_incluidos_no_necesitan_re2(self):
        texto = "schema: scavengr.rules/v1\npackage: x\n"
        assert parse_rules(texto).package == "x"


class TestFachada:
    @pytest.fixture
    def cat(self):
        return catalogo(
            tabla("public", "productos", [col("receta_maestra", "text")]),
        )

    def test_dictionary_y_report(self, cat, propias, tmp_path):
        d = sg.dictionary(cat, tmp_path / "d.json", rules=[propias])
        assert d.sensitivity_counts["ALTO"] == 1
        sin = sg.dictionary(cat, tmp_path / "d2.json")
        assert sin.sensitivity_counts["ALTO"] == 0
        sg.report(cat, tmp_path / "r.json", rules=str(propias))
        seguridad = json.loads((tmp_path / "r.json").read_text("utf-8"))["analisis"][
            "seguridad_sensibilidad"
        ]
        assert [c["columna"] for c in seguridad["columnas_sensibles"]] == [
            "receta_maestra"
        ]

    def test_scan(self, cat, propias):
        from unittest import mock

        from sqlalchemy import Engine

        from scavengr.infrastructure.source import ScanResult

        with mock.patch(
            "scavengr.infrastructure.source.scan",
            return_value=ScanResult(catalog=cat, read_only=True),
        ):
            resultado = sg.scan(
                mock.MagicMock(spec=Engine), rules=load_rules([propias])
            )
        assert resultado.tables[0].columns[0].classification.package == "mi-empresa"


# ------------------------------------------------------------------------- CLI


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    for var in [k for k in os.environ if k.startswith(("DB_", "SOURCE_", "SCAVENGR_"))]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.chdir(tmp_path)
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    cat = catalogo(tabla("public", "productos", [col("receta_maestra", "text")]))
    (tmp_path / "esquema.json").write_text(cat.to_json(), encoding="utf-8")
    yield tmp_path
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def _cli(capsys, *argv):
    codigo = cli.main(list(argv))
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


def _altos(ruta):
    return [
        f["NOMBRE_DATO"]
        for f in json.loads(ruta.read_text("utf-8"))
        if f["SENSIBILIDAD"] == "ALTO"
    ]


class TestCLI:
    def test_dictionary_con_rules(self, entorno, propias, capsys):
        codigo, out, err = _cli(
            capsys,
            "dictionary",
            "-i",
            "esquema.json",
            "-o",
            "d.json",
            "--rules",
            str(propias),
        )
        assert codigo == 0, err
        assert _altos(entorno / "d.json") == ["receta_maestra"]
        assert "Reglas: base, co-ley1581, pci, gdpr, mi-empresa" in out

    def test_sin_rules_no_dice_nada(self, entorno, capsys):
        codigo, out, _ = _cli(
            capsys, "dictionary", "-i", "esquema.json", "-o", "d.json"
        )
        assert codigo == 0 and "Reglas:" not in out
        assert _altos(entorno / "d.json") == []

    def test_report_con_rules(self, entorno, propias, capsys):
        codigo, out, err = _cli(
            capsys,
            "report",
            "-i",
            "esquema.json",
            "-o",
            "r.json",
            "--rules",
            str(propias),
        )
        assert codigo == 0, err
        assert "mi-empresa" in out

    def test_varias_rules(self, entorno, propias, tmp_path, capsys):
        otra = tmp_path / "otra.yaml"
        otra.write_text(
            "schema: scavengr.rules/v1\npackage: otra\nextends:\n"
            "  personal: {terms: [ficha]}\n",
            encoding="utf-8",
        )
        codigo, out, err = _cli(
            capsys,
            "dictionary",
            "-i",
            "esquema.json",
            "-o",
            "d.json",
            "--rules",
            str(propias),
            "--rules",
            str(otra),
        )
        assert codigo == 0, err
        assert "mi-empresa, otra" in out

    def test_scavengr_rules_del_entorno(
        self, entorno, propias, tmp_path, monkeypatch, capsys
    ):
        otra = tmp_path / "otra.yaml"
        otra.write_text("schema: scavengr.rules/v1\npackage: otra\n", encoding="utf-8")
        monkeypatch.setenv("SCAVENGR_RULES", f"{propias}, {otra}")
        codigo, out, err = _cli(
            capsys, "dictionary", "-i", "esquema.json", "-o", "d.json"
        )
        assert codigo == 0, err
        assert "mi-empresa, otra" in out
        assert _altos(entorno / "d.json") == ["receta_maestra"]

    def test_rules_reemplaza_al_entorno(
        self, entorno, propias, tmp_path, monkeypatch, capsys
    ):
        monkeypatch.setenv("SCAVENGR_RULES", str(tmp_path / "no-existe.yaml"))
        codigo, out, err = _cli(
            capsys,
            "dictionary",
            "-i",
            "esquema.json",
            "-o",
            "d.json",
            "--rules",
            str(propias),
        )
        assert codigo == 0, err

    def test_extract_con_rules(self, entorno, propias, capsys):
        env = entorno / "lab.env"
        env.write_text(
            "DB_TYPE=postgresql\nDB_HOST=h\nDB_NAME=scv\nDB_USER=u\nDB_PASSWORD=p\n",
            "utf-8",
        )
        cat = catalogo(tabla("public", "productos", [col("receta_maestra", "text")]))
        with fuente(cat):
            codigo, out, err = _cli(
                capsys,
                "extract",
                "--env-file",
                str(env),
                "-o",
                "e.json",
                "--rules",
                str(propias),
            )
        assert codigo == 0, err
        datos = json.loads((entorno / "e.json").read_text("utf-8"))
        clasificacion = datos["tables"][0]["columns"][0]["classification"]
        assert (clasificacion["level"], clasificacion["package"]) == (
            "ALTO",
            "mi-empresa",
        )

    @pytest.mark.parametrize(
        "contenido, mensaje",
        [
            (PROPIAS.replace("level: ALTO", "level: ALTISIMO"), "línea"),
            ("a: &a [1]\nb: *a\n", "alias"),
            ("x" * (2 * 1024 * 1024), "límite"),
        ],
        ids=["modelo", "bomba", "tamano"],
    )
    def test_reglas_invalidas_sin_traceback(
        self, entorno, tmp_path, capsys, contenido, mensaje
    ):
        ruta = tmp_path / "malas.yaml"
        ruta.write_text(contenido, encoding="utf-8")
        codigo, out, err = _cli(
            capsys,
            "dictionary",
            "-i",
            "esquema.json",
            "-o",
            "d.json",
            "--rules",
            str(ruta),
        )
        assert codigo == 1
        assert "malas.yaml" in err and mensaje in err
        assert "Traceback" not in err + out
        assert not (entorno / "d.json").exists()

    def test_reglas_que_no_existen(self, entorno, capsys):
        codigo, _, err = _cli(
            capsys,
            "dictionary",
            "-i",
            "esquema.json",
            "-o",
            "d.json",
            "--rules",
            "no.yaml",
        )
        assert codigo == 1 and "no.yaml" in err
