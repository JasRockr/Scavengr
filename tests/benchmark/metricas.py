"""Mide un clasificador de sensibilidad contra ``tests/benchmark/clasificacion.csv``.

Definiciones (las del protocolo, ``tests/benchmark/README.md``):

- **Recall**: de las columnas con nivel real MEDIO o más, cuántas recibe el
  clasificador en su nivel real o en uno mayor.
- **Precisión en un nivel N** (ALTO, CRÍTICO): de las columnas que el clasificador
  pone en N, cuántas tienen nivel real N o mayor. Poner en ALTO algo CRÍTICO es un
  fallo de recall, no de precisión.
- **Falsos positivos**: de las columnas con nivel real BAJO, cuántas reciben MEDIO o
  más.

Uso::

    python -m tests.benchmark.metricas                 # desarrollo, prueba y todo
    python -m tests.benchmark.metricas --fallos dev    # lista los fallos de desarrollo
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

BENCHMARK = Path(__file__).resolve().parent / "clasificacion.csv"
ORDEN = {"BAJO": 0, "MEDIO": 1, "ALTO": 2, "CRÍTICO": 3}
NIVELES = ("CRÍTICO", "ALTO", "MEDIO", "BAJO")

# (tabla, columna, tipo) -> nivel
Clasificador = Callable[[str, str, str], str]


def leer(ruta: Path = BENCHMARK) -> list[dict[str, str]]:
    with ruta.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _proporcion(a: int, b: int) -> float:
    return a / b if b else 1.0


@dataclass
class Medida:
    filas: int = 0
    positivos: int = 0
    aciertos: int = 0
    negativos: int = 0
    falsos_positivos: int = 0
    # (real, predicho) -> filas
    confusion: Counter[tuple[str, str]] = field(default_factory=Counter)
    # (fila, predicho, tipo): "no detectado", "subclasificado", "sobreclasificado"
    # o "falso positivo"
    fallos: list[tuple[dict[str, str], str, str]] = field(default_factory=list)
    _total: Counter[str] = field(default_factory=Counter)
    _bien: Counter[str] = field(default_factory=Counter)

    @property
    def recall(self) -> float:
        return _proporcion(self.aciertos, self.positivos)

    @property
    def tasa_falsos_positivos(self) -> float:
        return _proporcion(self.falsos_positivos, self.negativos)

    def precision(self, nivel: str) -> float:
        predichos = sum(n for (_, p), n in self.confusion.items() if p == nivel)
        correctos = sum(
            n
            for (r, p), n in self.confusion.items()
            if p == nivel and ORDEN[r] >= ORDEN[nivel]
        )
        return _proporcion(correctos, predichos)

    def recall_por_categoria(self) -> dict[str, tuple[int, int]]:
        """Categoría -> (aciertos, positivos), solo de las columnas con nivel real
        MEDIO o más."""
        return {c: (self._bien[c], n) for c, n in sorted(self._total.items())}


def medir(filas: Iterable[dict[str, str]], clasificar: Clasificador) -> Medida:
    m = Medida()
    for fila in filas:
        real = fila["level"]
        predicho = clasificar(
            fila["table_name"], fila["column_name"], fila["data_type"]
        )
        if predicho not in ORDEN:
            raise ValueError(f"{fila['column_name']}: nivel desconocido {predicho!r}")
        m.filas += 1
        m.confusion[(real, predicho)] += 1
        if real == "BAJO":
            m.negativos += 1
            if predicho != "BAJO":
                m.falsos_positivos += 1
                m.fallos.append((fila, predicho, "falso positivo"))
            continue
        m.positivos += 1
        m._total[fila["category"]] += 1
        if ORDEN[predicho] >= ORDEN[real]:
            m.aciertos += 1
            m._bien[fila["category"]] += 1
            if ORDEN[predicho] > ORDEN[real]:
                # No es un fallo de recall, pero baja la precisión.
                m.fallos.append((fila, predicho, "sobreclasificado"))
        else:
            tipo = "no detectado" if predicho == "BAJO" else "subclasificado"
            m.fallos.append((fila, predicho, tipo))
    return m


def clasificador_actual() -> Clasificador:
    """El clasificador de la librería, que hoy solo mira el nombre de la columna."""
    from scavengr.core.services import SensitivityAnalyzerService

    svc = SensitivityAnalyzerService()

    def clasificar(tabla: str, columna: str, tipo: str) -> str:
        return svc.analyze_sensitivity(columna)["nivel"]

    return clasificar


def por_particion(
    filas: list[dict[str, str]], clasificar: Clasificador
) -> dict[str, Medida]:
    return {
        "dev": medir((f for f in filas if f["split"] == "dev"), clasificar),
        "test": medir((f for f in filas if f["split"] == "test"), clasificar),
        "todo": medir(filas, clasificar),
    }


def _pct(x: float) -> str:
    return f"{x * 100:.1f} %"


def tabla(medidas: dict[str, Medida]) -> str:
    lineas = [
        "| Conjunto | Filas | Recall | Precisión ALTO | Precisión CRÍTICO "
        "| Falsos positivos |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for nombre, m in medidas.items():
        lineas.append(
            f"| {nombre} | {m.filas} | {_pct(m.recall)} ({m.aciertos}/{m.positivos}) "
            f"| {_pct(m.precision('ALTO'))} | {_pct(m.precision('CRÍTICO'))} "
            f"| {_pct(m.tasa_falsos_positivos)} "
            f"({m.falsos_positivos}/{m.negativos}) |"
        )
    return "\n".join(lineas)


def matriz(m: Medida) -> str:
    cabecera = "| Real \\ Predicho | " + " | ".join(NIVELES) + " |"
    lineas = [cabecera, "| --- |" + " ---: |" * len(NIVELES)]
    for real in NIVELES:
        celdas = " | ".join(str(m.confusion[(real, p)]) for p in NIVELES)
        lineas.append(f"| {real} | {celdas} |")
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--fallos",
        choices=("dev", "test", "todo"),
        help="lista los fallos de ese conjunto",
    )
    args = parser.parse_args(argv)
    medidas = por_particion(leer(), clasificador_actual())
    print(tabla(medidas))
    print()
    print(matriz(medidas["todo"]))
    print()
    print("| Categoría | Recall (todo) |")
    print("| --- | ---: |")
    for categoria, (bien, total) in medidas["todo"].recall_por_categoria().items():
        print(f"| {categoria} | {_pct(bien / total)} ({bien}/{total}) |")
    if args.fallos:
        print()
        for fila, predicho, tipo in medidas[args.fallos].fallos:
            print(
                f"{tipo:<16} {fila['level']:>7} -> {predicho:<7} "
                f"{fila['table_name']}.{fila['column_name']} ({fila['concept']})"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
