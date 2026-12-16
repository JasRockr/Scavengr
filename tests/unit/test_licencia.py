"""Licencia Apache-2.0 desde la 0.0.5 (PR 11a, confirmada por el autor el 14 dic 2026).

Las versiones publicadas hasta la 0.0.4.post1 siguen bajo MIT. ``LICENSE`` es el texto
oficial de apache.org (se comprueba por su huella), ``NOTICE`` lleva el aviso de
copyright y el paquete lo declara como expresión SPDX (PEP 639), con los dos archivos
dentro del wheel.
"""

import hashlib
import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
# Huella de https://www.apache.org/licenses/LICENSE-2.0.txt (11,358 bytes)
APACHE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"


def test_license_es_el_texto_oficial():
    datos = (RAIZ / "LICENSE").read_bytes()
    assert hashlib.sha256(datos).hexdigest() == APACHE_SHA256


def test_notice_con_el_aviso_de_copyright():
    notice = (RAIZ / "NOTICE").read_text(encoding="utf-8")
    assert "Scavengr" in notice
    assert "Copyright 2025 Json Rivera" in notice


def test_pyproject_declara_apache():
    proyecto = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    assert proyecto["license"] == "Apache-2.0"
    assert proyecto["license-files"] == ["LICENSE", "NOTICE"]
    # Con una expresión SPDX, PEP 639 no admite clasificadores de licencia
    assert not any(c.startswith("License ::") for c in proyecto.get("classifiers", []))


def test_la_documentacion_dice_apache_y_que_las_anteriores_siguen_en_mit():
    for ruta in ("README.md", "docs/index.md"):
        texto = (RAIZ / ruta).read_text(encoding="utf-8")
        assert "Apache-2.0" in texto, ruta
        assert re.search(r"0\.0\.4\.post1.*MIT", texto), ruta
    pie = (RAIZ / "index.html").read_text(encoding="utf-8")
    assert "Apache-2.0" in pie and "· MIT<" not in pie


def test_el_wheel_lleva_la_licencia(tmp_path):
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            str(RAIZ),
            "--no-deps",
            "-q",
            "-w",
            str(tmp_path),
        ],
        check=True,
        capture_output=True,
    )
    wheel = next(tmp_path.glob("scavengr-*.whl"))
    with zipfile.ZipFile(wheel) as zf:
        nombres = zf.namelist()
        metadata = zf.read(
            next(n for n in nombres if n.endswith(".dist-info/METADATA"))
        ).decode()
    assert "License-Expression: Apache-2.0" in metadata
    assert "License-File: LICENSE" in metadata and "License-File: NOTICE" in metadata
    assert any(n.endswith(".dist-info/licenses/LICENSE") for n in nombres)
    assert any(n.endswith(".dist-info/licenses/NOTICE") for n in nombres)
