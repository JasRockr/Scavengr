"""[A4] Las etiquetas del corpus de `validate` coinciden con el parser oficial.

Si alguien agrega un archivo a `tests/fixtures/dbml/` en la carpeta equivocada, esta prueba
lo avisa, y `validate` coincide con `@dbml/core` en el 100 % del corpus.
"""

from pathlib import Path

import pytest

from scavengr.application import ValidateDBML

pytestmark = pytest.mark.lab

CORPUS = Path(__file__).resolve().parents[2] / "fixtures" / "dbml"
ARCHIVOS = sorted(CORPUS.glob("*/*.dbml"))


@pytest.mark.parametrize("path", ARCHIVOS, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_validate_coincide_con_dbml_core(path, dbml_check):
    oficial = dbml_check(path.read_text(encoding="utf-8"))["valid"]
    assert oficial == (path.parent.name == "validos"), (
        "archivo en la carpeta equivocada"
    )
    assert ValidateDBML().execute(str(path)).is_valid == oficial
