"""Las capturas de la página de inicio son la salida real y actual de la CLI.

Regenera las capturas en una copia del repositorio y exige que coincidan con las
publicadas: si la salida de Scavengr cambia, hay que volver a correr
`python scripts/capturas_pagina.py`.
"""

import importlib.util
import shutil
from pathlib import Path

import pytest

pytestmark = pytest.mark.lab

RAIZ = Path(__file__).resolve().parents[3]


def test_capturas_al_dia(tmp_path, lab_connect):
    lab_connect("postgres", "lector")  # salta (o falla en CI) si el laboratorio no está
    lab_connect("mssql", "admin")
    shutil.copy(RAIZ / "index.html", tmp_path / "index.html")
    spec = importlib.util.spec_from_file_location("capturas_pagina", RAIZ / "scripts" / "capturas_pagina.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    assert modulo.main(["--raiz", str(tmp_path)]) == 0

    assert (tmp_path / "index.html").read_text(encoding="utf-8") == (RAIZ / "index.html").read_text(encoding="utf-8")
    for nombre in ("extract.svg", "seguridad.svg"):
        generado = (tmp_path / "assets" / "capturas" / nombre).read_text(encoding="utf-8")
        publicado = (RAIZ / "assets" / "capturas" / nombre).read_text(encoding="utf-8")
        assert generado == publicado, f"{nombre} desactualizado: corre python scripts/capturas_pagina.py"
