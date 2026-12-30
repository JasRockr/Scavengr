"""La fachada ``import scavengr as sg`` contra el laboratorio (puerta de la Fase 1).

- La demo de ``examples/demo.py`` (10 líneas de código) escanea el PostgreSQL del
  laboratorio con ``lector`` y deja un DBML válido para ``@dbml/core`` y un JSON que
  valida contra ``scavengr.catalog/v2``.
- La contraseña del laboratorio (``Lect0r!;x=1``) no aparece en la salida, en los
  archivos ni en los logs, tampoco si se pasa en una URL.
"""

import ast
import json
import logging
import os
import subprocess
import sys
import warnings
from pathlib import Path
from urllib.parse import quote

import jsonschema
import pytest

import scavengr as sg
from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager
from tests.integration.lab.conftest import LAB

pytestmark = pytest.mark.lab

RAIZ = Path(__file__).resolve().parents[3]
DEMO = RAIZ / "examples" / "demo.py"
ESQUEMA = RAIZ / "schemas" / "catalog" / "v2.json"
MOTORES = {"postgres": "postgresql", "mariadb": "mysql", "mssql": "mssql"}


def _lineas_de_codigo(path: Path) -> int:
    """Líneas con código: sin el docstring, los comentarios ni las vacías."""
    arbol = ast.parse(path.read_text(encoding="utf-8"))
    docstring = arbol.body[0]
    saltar = set(range(docstring.lineno, docstring.end_lineno + 1))
    return sum(
        1
        for numero, linea in enumerate(path.read_text("utf-8").splitlines(), 1)
        if numero not in saltar and linea.strip() and not linea.lstrip().startswith("#")
    )


def test_la_demo_cabe_en_10_lineas():
    assert _lineas_de_codigo(DEMO) <= 10


@pytest.mark.parametrize("engine", list(MOTORES))
def test_demo(lab_env_file, dbml_check, tmp_path, engine):
    env = lab_env_file(engine, "lector")
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("DB_")}
    salida = subprocess.run(
        [sys.executable, str(DEMO), str(env)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=tmp_path,
        env={**entorno, "PYTHONIOENCODING": "utf-8"},
        check=False,
    )
    assert salida.returncode == 0, salida.stderr
    primera = salida.stdout.splitlines()[0]
    assert primera.startswith(f"{MOTORES[engine]} scv: ")

    dbml = (tmp_path / "esquema.dbml").read_text(encoding="utf-8")
    resultado = dbml_check(dbml)
    assert resultado["valid"], resultado["output"]

    # jsonschema está en el extra dev: sin él, la prueba falla en lugar de saltarse
    catalogo = json.loads((tmp_path / "esquema.json").read_text(encoding="utf-8"))
    jsonschema.validate(catalogo, json.loads(ESQUEMA.read_text(encoding="utf-8")))

    # La de MariaDB es "x": aparece en cualquier texto; las demás no deben aparecer
    clave = LAB[engine]["lector"][1]
    if len(clave) >= 6:
        for texto in (salida.stdout, salida.stderr, dbml, json.dumps(catalogo)):
            assert clave not in texto


def test_scan_con_url_igual_que_extract(lab_env_file, caplog):
    """Con la URL (la contraseña lleva ``;`` y ``!``), el mismo catálogo que
    ``extract``, y la contraseña no llega a los logs."""
    cfg = LAB["postgres"]
    usuario, clave = cfg["lector"]
    url = (
        f"postgresql://{usuario}:{quote(clave, safe='')}@{cfg['host']}:"
        f"{cfg['port']}/{cfg['database']}"
    )
    with caplog.at_level(logging.DEBUG, logger="scavengr"):
        desde_url = sg.scan(url)
    assert clave not in caplog.text and quote(clave, safe="") not in caplog.text

    config = EnvConfigManager(str(lab_env_file("postgres", "lector"))).get_db_config()
    extraido = ExtractMetadata(config).execute("e.dbml").catalog
    assert extraido is not None
    assert desde_url.model_copy(update={"extracted_at": None}) == extraido.model_copy(
        update={"extracted_at": None}
    )


def test_scan_avisa_que_sa_puede_escribir(lab_env_file):
    """SQL Server no tiene sesión de solo lectura: con ``sa``, ``sg.scan`` lo avisa
    con ``ScavengrSecurityWarning``, como el recuadro de la CLI."""
    env = lab_env_file("mssql", "admin")
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        catalogo = sg.scan(env_file=env)
    seguridad = [
        a for a in avisos if issubclass(a.category, sg.ScavengrSecurityWarning)
    ]
    assert seguridad and "puede escribir" in str(seguridad[0].message)
    assert len(catalogo.tables) == 6


def test_scan_con_lector_pg_sin_avisos_de_seguridad(lab_env_file):
    with warnings.catch_warnings():
        warnings.simplefilter("error", sg.ScavengrSecurityWarning)
        catalogo = sg.scan(env_file=lab_env_file("postgres", "lector"))
    assert len(catalogo.tables) == 9
