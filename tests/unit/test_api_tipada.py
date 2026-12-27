"""La API pública tiene tipos completos para quien la usa (puerta de la Fase 1).

``tests/typing/consumidor.py`` usa solo ``import scavengr as sg``; ``mypy --strict``
lo revisa como lo haría un proyecto que depende de Scavengr: si falta ``py.typed`` o
una función de la fachada queda sin tipos, falla.
"""

import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
CONSUMIDOR = RAIZ / "tests" / "typing" / "consumidor.py"

pytest.importorskip("mypy")


def test_consumidor_pasa_mypy_estricto():
    salida = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--strict",
            "--no-incremental",
            # Sin la configuración del repositorio: como un proyecto externo
            "--config-file",
            str(RAIZ / "tests" / "typing" / "mypy.ini"),
            str(CONSUMIDOR),
        ],
        capture_output=True,
        text=True,
        cwd=RAIZ / "tests" / "typing",
        check=False,
    )
    assert salida.returncode == 0, salida.stdout + salida.stderr


def test_mypy_rechaza_lo_que_no_es_api_publica():
    """Un nombre que no existe, uno de la 0.0.5 (siguen en ejecución, con aviso) o una
    errata no pasan ``mypy --strict``: el paquete no los tipa como ``Any``."""
    negativo = RAIZ / "tests" / "typing" / "negativo.py"
    salida = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--strict",
            "--no-incremental",
            "--config-file",
            str(RAIZ / "tests" / "typing" / "mypy.ini"),
            str(negativo),
        ],
        capture_output=True,
        text=True,
        cwd=RAIZ / "tests" / "typing",
        check=False,
    )
    esperadas = [
        numero
        for numero, linea in enumerate(negativo.read_text("utf-8").splitlines(), 1)
        if "  # error" in linea
    ]
    marcadas = sorted(
        {
            int(linea.split(":")[1])
            for linea in salida.stdout.splitlines()
            if "negativo.py:" in linea and ": error:" in linea
        }
    )
    assert marcadas == esperadas, salida.stdout


def test_consumidor_solo_usa_la_fachada():
    texto = CONSUMIDOR.read_text(encoding="utf-8")
    imports = [
        linea
        for linea in texto.splitlines()
        if linea.startswith(("import ", "from ")) and "scavengr" in linea
    ]
    assert imports == ["import scavengr as sg"]
