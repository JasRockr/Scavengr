"""Las capturas de la página de inicio son la salida real y actual de la CLI.

Regenera las capturas en una copia del repositorio y exige que coincidan con las
publicadas: si la salida de Scavengr cambia, hay que volver a correr
`python scripts/capturas_pagina.py --instalador`.
"""

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.lab

RAIZ = Path(__file__).resolve().parents[3]


def _modulo():
    spec = importlib.util.spec_from_file_location(
        "capturas_pagina", RAIZ / "scripts" / "capturas_pagina.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _comparar(tmp_path, nombre):
    generado = (tmp_path / "assets" / "capturas" / nombre).read_text(encoding="utf-8")
    publicado = (RAIZ / "assets" / "capturas" / nombre).read_text(encoding="utf-8")
    assert generado == publicado, (
        f"{nombre} desactualizado: corre python scripts/capturas_pagina.py"
    )


def test_capturas_al_dia(tmp_path, lab_connect):
    lab_connect("postgres", "lector")  # salta (o falla en CI) si el laboratorio no está
    lab_connect("mssql", "admin")
    shutil.copy(RAIZ / "index.html", tmp_path / "index.html")

    assert _modulo().main(["--raiz", str(tmp_path)]) == 0

    assert (tmp_path / "index.html").read_text(encoding="utf-8") == (
        RAIZ / "index.html"
    ).read_text(encoding="utf-8")
    for nombre in ("extract.svg", "seguridad.svg", "bienvenida.svg"):
        _comparar(tmp_path, nombre)


def test_captura_del_instalador_al_dia(tmp_path):
    """El modo de prueba de install.sh en el contenedor fijado (necesita Docker)."""
    try:
        docker = (
            subprocess.run(
                ["docker", "info"], capture_output=True, timeout=60
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        docker = False
    if not docker:
        if os.environ.get("SCAVENGR_LAB_REQUIRED"):
            pytest.fail("Docker no responde y el laboratorio es obligatorio")
        pytest.skip("Docker no está disponible")
    modulo = _modulo()
    salida = modulo._instalador()
    svg, _ = modulo._svg(
        modulo.ORDEN_INSTALADOR, salida, "instalador", modulo.ANCHO_README
    )
    (tmp_path / "assets" / "capturas").mkdir(parents=True)
    (tmp_path / "assets" / "capturas" / "instalador.svg").write_text(
        svg, encoding="utf-8", newline="\n"
    )
    _comparar(tmp_path, "instalador.svg")
