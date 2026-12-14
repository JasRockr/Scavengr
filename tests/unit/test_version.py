"""Una sola versión en todo el paquete (PR 10f, auditoría del 14 dic 2026).

``GenerateReport()`` sin argumentos escribía ``version_scavengr: "0.0.1"`` en el
informe: solo la CLI le pasaba la versión real. Y si faltaba ``_version.py`` (una copia
sin instalar), el paquete decía ``0.0.1`` y la CLI ``unknown``.
"""

import json
import subprocess
import sys

import scavengr
from scavengr import cli
from scavengr.application.report import GenerateReport


def test_el_informe_lleva_la_version_del_paquete(tmp_path):
    dbml = tmp_path / "e.dbml"
    dbml.write_text("Table public.t {\n  id int [pk]\n}\n", encoding="utf-8")
    salida = tmp_path / "i.json"
    assert GenerateReport().execute(str(dbml), str(salida)).success
    informe = json.loads(salida.read_text(encoding="utf-8"))
    assert informe["metadatos"]["version_scavengr"] == scavengr.__version__


def test_la_cli_usa_la_version_del_paquete():
    assert cli.__version__ == scavengr.__version__


def test_sin_version_generada_dice_unknown():
    # Una copia sin instalar no tiene _version.py: se dice, no se inventa una versión
    codigo = (
        "import sys; sys.modules['scavengr._version'] = None; "
        "import scavengr, scavengr.cli; "
        "print(scavengr.__version__, scavengr.cli.__version__)"
    )
    r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["unknown", "unknown"]
