"""Muestreo opcional de valores (PR 2e) [C5].

Decisiones del autor (D6 y 30 dic 2026):

- Apagado por defecto. Con ``--sample`` (``sample=`` en ``sg.scan``) lee hasta 1000
  filas por tabla con un tiempo límite de 5 s; ``--sample-rows``,
  ``--sample-timeout``, ``SCAVENGR_SAMPLE_ROWS`` y ``SCAVENGR_SAMPLE_TIMEOUT`` los
  cambian, con topes de 10 000 filas y 60 s.
- Solo conteos y patrones: ningún valor en logs, caché, catálogo ni salidas.
- Validadores: Luhn, NIT con DV y correo son fuertes (si ≥ 80 % de los no nulos, y al
  menos 5, los pasan, la columna sube a esa categoría); cédula y teléfono solo apoyan
  a un nombre que ya los sugiere. La evidencia nunca baja el nivel.
- Lo que no se pudo muestrear (permiso, tiempo) se avisa con los objetos.
"""

from __future__ import annotations

import json
import logging

import pytest
import sqlalchemy as sa

from scavengr.application.classification import classify_catalog
from scavengr.catalog import Catalog
from scavengr.sampling import (
    MAX_ROWS,
    MAX_TIMEOUT,
    ColumnSample,
    SampleOptions,
    sample_catalog,
)
from scavengr.sampling.validators import (
    count_matches,
    is_cedula,
    is_email,
    is_luhn,
    is_nit,
    is_phone,
)
from scavengr.utils.exceptions import ConfigError
from tests.unit.fuente_falsa import catalogo, col, tabla

# Valores sembrados: ninguno puede aparecer en lo que escribe Scavengr
TARJETAS = [
    "4111111111111111",
    "5500000000000004",
    "340000000000009",
    "6011000000000004",
    "4012888888881881",
    "378282246310005",
]
CORREOS = [
    "ana.perez@ejemplo.co",
    "luis@correo.com",
    "maria@dominio.org",
    "pepe@empresa.com.co",
    "zoe@mail.net",
    "juan@site.io",
]
NITS = [
    "900123456-8",
    "800197268-4",
    "890903938-8",
    "860002964-4",
    "830114921-1",
    "900373913-4",
]


class TestValidadores:
    @pytest.mark.parametrize("valor", TARJETAS)
    def test_luhn_valido(self, valor):
        assert is_luhn(valor)

    @pytest.mark.parametrize(
        "valor", ["4111111111111112", "1234", "4111-1111-1111-1111x", "", "abc"]
    )
    def test_luhn_invalido(self, valor):
        assert not is_luhn(valor)

    def test_luhn_acepta_separadores(self):
        assert is_luhn("4111 1111 1111 1111") and is_luhn("4111-1111-1111-1111")

    @pytest.mark.parametrize("valor", NITS)
    def test_nit_con_digito_de_verificacion(self, valor):
        assert is_nit(valor)

    @pytest.mark.parametrize("valor", ["900123456-7", "900123456", "abc-1", "-1"])
    def test_nit_invalido(self, valor):
        assert not is_nit(valor)

    @pytest.mark.parametrize("valor", CORREOS)
    def test_correo(self, valor):
        assert is_email(valor)

    @pytest.mark.parametrize(
        "valor",
        [
            "sin-arroba",
            "a@b",
            "@dominio.com",
            "a b@c.com",
            "a@@b.com",
            "x" * 300 + "@a.co",
        ],
    )
    def test_no_correo(self, valor):
        assert not is_email(valor)

    def test_cedula_y_telefono(self):
        assert is_cedula("1020304050") and is_cedula("79123456")
        assert not is_cedula("12345") and not is_cedula("12345678901")
        assert is_phone("+57 300 123 4567") and is_phone("(601) 555-1234")
        assert not is_phone("12") and not is_phone("abc1234567")

    def test_cuenta_sin_guardar_los_valores(self):
        conteo = count_matches(["4111111111111111", None, "x", "ana@ejemplo.co"])
        assert conteo.rows == 4 and conteo.non_null == 3
        assert conteo.matches["luhn"] == 1 and conteo.matches["email"] == 1
        assert "4111111111111111" not in repr(conteo)

    def test_lineal_con_textos_largos(self):
        import time

        inicio = time.perf_counter()
        count_matches(["a" * 100_000 + "@" + "b" * 100_000] * 50)
        assert time.perf_counter() - inicio < 1


class TestOpciones:
    def test_por_defecto(self):
        o = SampleOptions()
        assert (o.rows, o.timeout) == (1000, 5.0)

    @pytest.mark.parametrize(
        "rows, timeout", [(0, 5), (MAX_ROWS + 1, 5), (10, 0), (10, MAX_TIMEOUT + 1)]
    )
    def test_topes(self, rows, timeout):
        with pytest.raises(ConfigError):
            SampleOptions(rows=rows, timeout=timeout)


@pytest.fixture
def engine(tmp_path):
    """SQLite con datos sintéticos: el muestreo es el mismo SQL de SQLAlchemy."""
    motor = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with motor.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE pagos (id INTEGER, c1 TEXT, correo TEXT, nit TEXT, "
            "tarjeta TEXT, foto BLOB)"
        )
        for i, (t, c, n) in enumerate(zip(TARJETAS, CORREOS, NITS, strict=True)):
            conn.exec_driver_sql(
                "INSERT INTO pagos VALUES (?, ?, ?, ?, ?, ?)",
                (i, t, c, n, f"no-es-tarjeta-{i}", b"\x00"),
            )
    return motor


@pytest.fixture
def cat() -> Catalog:
    return catalogo(
        tabla(
            "main",
            "pagos",
            [
                col("id", "integer"),
                col("c1", "text"),
                col("correo", "text"),
                col("nit", "text"),
                col("tarjeta", "text"),
                col("foto", "blob"),
            ],
        )
    )


class TestMuestreo:
    def test_conteos_por_columna(self, engine, cat):
        resultado = sample_catalog(engine, cat, SampleOptions(rows=100))
        c1 = resultado.samples[("main", "pagos", "c1")]
        assert isinstance(c1, ColumnSample)
        assert (c1.rows, c1.non_null, c1.matches["luhn"]) == (6, 6, 6)
        assert resultado.samples[("main", "pagos", "correo")].matches["email"] == 6
        assert resultado.samples[("main", "pagos", "nit")].matches["nit"] == 6
        # binarios y fechas no se leen
        assert ("main", "pagos", "foto") not in resultado.samples
        assert resultado.warnings == []

    def test_limite_de_filas(self, engine, cat):
        resultado = sample_catalog(engine, cat, SampleOptions(rows=2))
        assert resultado.samples[("main", "pagos", "c1")].rows == 2

    def test_la_evidencia_sube_el_nivel(self, engine, cat):
        muestras = sample_catalog(engine, cat, SampleOptions()).samples
        clasificado = classify_catalog(cat, samples=muestras)
        columnas = {c.name: c.classification for c in clasificado.tables[0].columns}
        # «c1» no dice nada; sus valores pasan Luhn
        assert (columnas["c1"].level, columnas["c1"].category) == ("CRÍTICO", "pago")
        assert "Luhn" in columnas["c1"].explanation
        assert columnas["c1"].evidence.pattern_matches["luhn"] == 6
        # el nombre dice tarjeta y ningún valor pasa Luhn: misma categoría, menos
        # confianza, y se explica
        sin = classify_catalog(cat).tables[0].columns[4].classification
        assert columnas["tarjeta"].level == sin.level
        assert columnas["tarjeta"].confidence < sin.confidence
        assert "ninguno" in columnas["tarjeta"].explanation.lower()
        # la evidencia nunca baja el nivel
        assert columnas["id"].level == "BAJO"

    def test_sin_valores_en_el_catalogo_ni_en_los_logs(self, engine, cat, caplog):
        caplog.set_level(logging.DEBUG, logger="scavengr")
        muestras = sample_catalog(engine, cat, SampleOptions()).samples
        texto = classify_catalog(cat, samples=muestras).to_json()
        for valor in TARJETAS + CORREOS + NITS:
            assert valor not in texto
            assert valor not in caplog.text
        assert json.loads(texto)  # sigue siendo un catálogo válido

    def test_una_tabla_que_no_se_puede_leer_se_avisa(self, engine):
        cat = catalogo(
            tabla("main", "no_existe", [col("x", "text")]),
            tabla("main", "pagos", [col("c1", "text")]),
        )
        resultado = sample_catalog(engine, cat, SampleOptions())
        assert ("main", "pagos", "c1") in resultado.samples
        (aviso,) = resultado.warnings
        assert aviso.code == "sample_incomplete"
        assert aviso.objects == ["main.no_existe"]
        assert "no_existe" in aviso.message
        assert aviso.message.startswith("No se pudo muestrear 1 tabla")


class TestSalidas:
    def test_extract_con_muestreo(self, engine, cat, tmp_path, caplog):
        """El catálogo de extract lleva los conteos; ni él, ni la caché, ni los
        logs llevan los valores."""
        from unittest import mock

        from scavengr.application import ExtractMetadata
        from scavengr.infrastructure.source import ScanResult

        caplog.set_level(logging.DEBUG, logger="scavengr")
        salida = tmp_path / "e.json"
        with (
            mock.patch(
                "scavengr.application.extract.create_engine_from_config",
                return_value=engine,
            ),
            mock.patch(
                "scavengr.application.extract.scan",
                return_value=ScanResult(catalog=cat, read_only=True),
            ),
        ):
            resultado = ExtractMetadata(
                {"type": "postgresql", "host": "h", "database": "scv"},
                sample=SampleOptions(rows=50),
            ).execute(str(salida))
        assert resultado.success, resultado.error_message
        texto = salida.read_text("utf-8")
        datos = json.loads(texto)
        c1 = datos["tables"][0]["columns"][1]["classification"]
        assert c1["level"] == "CRÍTICO"
        assert c1["evidence"] == {
            "sampled_rows": 6,
            "non_null": 6,
            # dos tarjetas de 15 dígitos también tienen forma de teléfono: por eso
            # el teléfono solo apoya a un nombre, nunca sube el nivel
            "pattern_matches": {"luhn": 6, "phone": 2},
        }
        for valor in TARJETAS + CORREOS + NITS:
            assert valor not in texto and valor not in caplog.text

    def test_sin_muestreo_no_se_lee_ninguna_fila(self, cat):
        clasificado = classify_catalog(cat)
        assert all(
            c.classification.evidence is None for c in clasificado.tables[0].columns
        )


def test_el_diccionario_aplica_la_evidencia_del_catalogo(engine, cat, tmp_path):
    """Un diccionario hecho desde un catálogo muestreado no lo contradice."""
    import scavengr as sg

    muestras = sample_catalog(engine, cat, SampleOptions()).samples
    clasificado = classify_catalog(cat, samples=muestras)
    salida = tmp_path / "d.json"
    sg.dictionary(clasificado, salida)
    filas = {f["NOMBRE_DATO"]: f for f in json.loads(salida.read_text("utf-8"))}
    assert filas["c1"]["SENSIBILIDAD"] == "CRÍTICO"
    assert "Luhn" in filas["c1"]["EXPLICACION_SENSIBILIDAD"]
    # el mismo catálogo leído de su JSON da lo mismo
    ruta = tmp_path / "c.json"
    ruta.write_text(clasificado.to_json(), encoding="utf-8")
    sg.dictionary(str(ruta), tmp_path / "d2.json")
    filas2 = json.loads((tmp_path / "d2.json").read_text("utf-8"))
    assert {f["NOMBRE_DATO"]: f["SENSIBILIDAD"] for f in filas2}["c1"] == "CRÍTICO"


def test_sg_scan_con_muestreo(engine, cat):
    from unittest import mock

    import scavengr as sg
    from scavengr.infrastructure.source import ScanResult

    with mock.patch(
        "scavengr.infrastructure.source.scan",
        return_value=ScanResult(catalog=cat, read_only=True),
    ):
        con = sg.scan(engine, sample=True)
        sin = sg.scan(engine)
        limitado = sg.scan(engine, sample=SampleOptions(rows=1))
    assert con.tables[0].columns[1].classification.level == "CRÍTICO"
    assert sin.tables[0].columns[1].classification.evidence is None
    assert limitado.tables[0].columns[1].classification.evidence.sampled_rows == 1


# ------------------------------------------------------------------------- CLI


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    import os

    for var in [k for k in os.environ if k.startswith(("DB_", "SOURCE_", "SCAVENGR_"))]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.chdir(tmp_path)
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    env = tmp_path / "lab.env"
    env.write_text(
        "DB_TYPE=postgresql\nDB_HOST=h\nDB_NAME=scv\nDB_USER=u\nDB_PASSWORD=p\n",
        "utf-8",
    )
    yield env
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def _extract(capsys, engine, cat, *argv):
    from unittest import mock

    from scavengr import cli
    from scavengr.infrastructure.source import ScanResult

    with (
        mock.patch(
            "scavengr.application.extract.create_engine_from_config",
            return_value=engine,
        ),
        mock.patch(
            "scavengr.application.extract.scan",
            return_value=ScanResult(catalog=cat, read_only=True),
        ),
    ):
        codigo = cli.main(["extract", *argv])
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


class TestCLI:
    def test_sample(self, entorno, engine, cat, capsys):
        codigo, out, err = _extract(
            capsys, engine, cat, "--env-file", str(entorno), "-o", "e.json", "--sample"
        )
        assert codigo == 0, err
        assert "Muestreo: hasta 1000 filas por tabla, 5 s por consulta" in out
        assert "permiso SELECT" in out
        datos = json.loads((entorno.parent / "e.json").read_text("utf-8"))
        assert datos["tables"][0]["columns"][1]["classification"]["level"] == "CRÍTICO"
        for valor in TARJETAS + CORREOS + NITS:
            assert valor not in out + err

    def test_sin_sample_no_muestrea(self, entorno, engine, cat, capsys):
        codigo, out, _ = _extract(
            capsys, engine, cat, "--env-file", str(entorno), "-o", "e.json"
        )
        assert codigo == 0 and "Muestreo" not in out
        datos = json.loads((entorno.parent / "e.json").read_text("utf-8"))
        assert datos["tables"][0]["columns"][1]["classification"]["evidence"] is None

    def test_limites_por_flag_y_por_entorno(
        self, entorno, engine, cat, capsys, monkeypatch
    ):
        monkeypatch.setenv("SCAVENGR_SAMPLE_ROWS", "3")
        monkeypatch.setenv("SCAVENGR_SAMPLE_TIMEOUT", "2.5")
        codigo, out, err = _extract(
            capsys, engine, cat, "--env-file", str(entorno), "-o", "e.json", "--sample"
        )
        assert codigo == 0, err
        assert "hasta 3 filas por tabla, 2.5 s por consulta" in out
        codigo, out, err = _extract(
            capsys,
            engine,
            cat,
            "--env-file",
            str(entorno),
            "-o",
            "e.json",
            "--sample",
            "--sample-rows",
            "2",
        )
        assert codigo == 0, err
        assert "hasta 2 filas" in out  # el flag manda
        datos = json.loads((entorno.parent / "e.json").read_text("utf-8"))
        evidencia = datos["tables"][0]["columns"][1]["classification"]["evidence"]
        assert evidencia["sampled_rows"] == 2

    @pytest.mark.parametrize(
        "argv, mensaje",
        [
            (["--sample", "--sample-rows", "0"], "entre 1 y 10000"),
            (["--sample", "--sample-rows", "20000"], "entre 1 y 10000"),
            (["--sample", "--sample-timeout", "120"], "60"),
            (["--sample-rows", "5"], "--sample"),
        ],
        ids=["cero", "demasiadas", "tiempo", "sin-sample"],
    )
    def test_limites_invalidos(self, entorno, engine, cat, capsys, argv, mensaje):
        codigo, _, err = _extract(
            capsys, engine, cat, "--env-file", str(entorno), "-o", "e.json", *argv
        )
        assert codigo == 1 and mensaje in err
        assert not (entorno.parent / "e.json").exists()

    def test_entorno_invalido(self, entorno, engine, cat, capsys, monkeypatch):
        monkeypatch.setenv("SCAVENGR_SAMPLE_ROWS", "mil")
        codigo, _, err = _extract(
            capsys, engine, cat, "--env-file", str(entorno), "-o", "e.json", "--sample"
        )
        assert codigo == 1 and "SCAVENGR_SAMPLE_ROWS" in err
