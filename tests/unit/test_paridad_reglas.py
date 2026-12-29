"""El clasificador con reglas YAML da lo mismo que el vocabulario en Python (PR 2b).

``tests/fixtures/clasificacion_paridad.tsv`` guarda la huella del resultado completo
(nivel, categoría, normativa, retención, observaciones, término y fuentes) que daba el
clasificador de la 0.5.0 para:

- cada nombre de columna del benchmark v2 y del de la auditoría;
- cada término del vocabulario, en snake_case y en PascalCase;
- cada término junto a una palabra de contexto no personal, antes y después;
- cada par de términos de dos categorías distintas del mismo nivel, en los dos
  órdenes: ahí se ve si un empate se resuelve distinto.

La paridad es la puerta del PR 2b; el PR 2c cambia los resultados a propósito y
reemplaza esta prueba por el trinquete del benchmark.

Para regenerar la huella (solo si un cambio de resultados es intencional)::

    python -m tests.unit.test_paridad_reglas
"""

from __future__ import annotations

import csv
import hashlib
import json
from itertools import permutations
from pathlib import Path

import pytest

from scavengr.core.services import SensitivityAnalyzerService
from tests.benchmark import metricas

RAIZ = Path(__file__).resolve().parents[2]
HUELLAS = RAIZ / "tests" / "fixtures" / "clasificacion_paridad.tsv"
AUDITORIA = RAIZ / "tests" / "benchmark" / "auditoria.csv"

# Vocabulario de la 0.5.0, por categoría y en su orden (el de ``_REGLAS``).
TERMINOS_050: dict[str, list[str]] = json.loads(
    (RAIZ / "tests" / "fixtures" / "vocabulario_050.json").read_text(encoding="utf-8")
)
NIVEL_050 = {
    "sensible": "CRÍTICO",
    "pago": "CRÍTICO",
    "credencial": "ALTO",
    "financiero": "ALTO",
    "personal": "ALTO",
    "indirecto": "MEDIO",
    "publico": "MEDIO",
    "comercial": "MEDIO",
}
CONTEXTO = ("producto", "cantidad", "empresa")


def _snake(termino: str) -> str:
    return termino.replace(" ", "_")


def _pascal(termino: str) -> str:
    return "".join(p.capitalize() for p in termino.split())


def nombres() -> list[str]:
    """Los nombres de la huella, sin repetir y en orden estable."""
    salida: list[str] = [f["column_name"] for f in metricas.leer()]
    with AUDITORIA.open(encoding="utf-8") as f:
        salida += [fila["column_name"] for fila in csv.DictReader(f)]
    todos = [t for terminos in TERMINOS_050.values() for t in terminos]
    for t in todos:
        salida += [_snake(t), _pascal(t)]
        salida += [f"{_snake(t)}_{c}" for c in CONTEXTO]
        salida += [f"{c}_{_snake(t)}" for c in CONTEXTO]
    for a, b in permutations(TERMINOS_050, 2):
        if NIVEL_050[a] != NIVEL_050[b]:
            continue
        for ta in TERMINOS_050[a]:
            for tb in TERMINOS_050[b]:
                salida.append(f"{_snake(ta)}_{_snake(tb)}")
    return list(dict.fromkeys(salida))


def huella(resultado: dict[str, str]) -> str:
    texto = json.dumps(resultado, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def _leer_huellas() -> dict[str, str]:
    with HUELLAS.open(encoding="utf-8", newline="") as f:
        return dict(csv.reader(f, delimiter="\t"))


def test_la_huella_cubre_los_nombres():
    assert list(_leer_huellas()) == nombres()


@pytest.fixture(scope="module")
def svc():
    return SensitivityAnalyzerService()


def test_mismo_resultado_que_la_050(svc):
    distintos = []
    for nombre, esperada in _leer_huellas().items():
        resultado = svc.analyze_sensitivity(nombre)
        if huella(resultado) != esperada:
            distintos.append((nombre, resultado["nivel"], resultado["termino"]))
    assert not distintos, distintos[:20]


def main() -> None:
    svc = SensitivityAnalyzerService()
    with HUELLAS.open("w", encoding="utf-8", newline="\n") as f:
        escritor = csv.writer(f, delimiter="\t", lineterminator="\n")
        for nombre in nombres():
            escritor.writerow([nombre, huella(svc.analyze_sensitivity(nombre))])
    print(f"Escrito {HUELLAS}")


if __name__ == "__main__":
    main()
