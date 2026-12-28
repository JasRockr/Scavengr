"""Genera ``tests/benchmark/clasificacion.csv`` a partir de ``conceptos.py``.

Es determinista: la misma lista de conceptos y la misma semilla dan el mismo archivo,
byte a byte (una prueba lo exige). Cada concepto usa su propio generador aleatorio,
sembrado con su id, así que agregar un concepto no cambia las filas de los demás.

Uso::

    python -m tests.benchmark.generar           # reescribe el CSV
    python -m tests.benchmark.generar --check   # falla si el CSV no está al día
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import random
import sys
from pathlib import Path

from tests.benchmark.conceptos import CONCEPTOS, NIVEL, TABLAS, Concepto

SEMILLA = "scavengr-benchmark-v2"
DESTINO = Path(__file__).resolve().parent / "clasificacion.csv"
COLUMNAS = [
    "table_name",
    "column_name",
    "data_type",
    "level",
    "category",
    "concept",
    "context",
    "style",
    "split",
]
PROPORCION_DESARROLLO = 0.7
PROPORCION_VARIANTES = 0.5

# Variantes con tilde, como aparecen en bases creadas con nombres en español.
TILDES = {
    "direccion": "dirección",
    "telefono": "teléfono",
    "contrasena": "contraseña",
    "numero": "número",
    "identificacion": "identificación",
    "religion": "religión",
    "diagnostico": "diagnóstico",
    "codigo": "código",
    "clinica": "clínica",
    "electronico": "electrónico",
    "politica": "política",
    "medica": "médica",
    "genero": "género",
    "cedula": "cédula",
    "ubicacion": "ubicación",
    "geolocalizacion": "geolocalización",
    "ocupacion": "ocupación",
    "profesion": "profesión",
    "nacion": "nación",
    "fotografia": "fotografía",
    "etnico": "étnico",
    "indigena": "indígena",
    "medicacion": "medicación",
    "patologia": "patología",
    "basico": "básico",
    "anos": "años",
    "campana": "campaña",
    "tamano": "tamaño",
    "categoria": "categoría",
    "periodo": "período",
}

# Prefijos de columna por tabla (``cli_nombre`` en ``clientes``). Ninguno coincide
# con un término del vocabulario.
PREFIJOS = {
    "clientes": "cli",
    "empleados": "emp",
    "pacientes": "pac",
    "estudiantes": "est",
    "contactos": "cto",
    "afiliados": "afi",
    "usuarios": "usr",
    "customers": "cust",
    "employees": "emp",
    "patients": "pat",
    "users": "usr",
    "productos": "prd",
    "pedidos": "ped",
    "facturas": "fac",
    "products": "prd",
    "orders": "ord",
    "pagos": "pag",
    "payments": "pay",
    "vehiculos": "veh",
    "sucursales": "suc",
    "bodegas": "bod",
    "empresas": "emp",
}

ESTILOS = ("snake", "camel", "pascal", "mayusculas", "prefijo", "junto", "tildes")


def _escribir(palabras: list[str], estilo: str, prefijo: str) -> str | None:
    """Escribe el nombre en un estilo; None si el estilo no aplica a esta forma."""
    if estilo == "snake":
        return "_".join(palabras)
    if estilo == "camel":
        if len(palabras) == 1:
            return None
        return palabras[0] + "".join(p.capitalize() for p in palabras[1:])
    if estilo == "pascal":
        return "".join(p.capitalize() for p in palabras)
    if estilo == "mayusculas":
        return "_".join(palabras).upper()
    if estilo == "prefijo":
        return f"{prefijo}_{'_'.join(palabras)}" if prefijo else None
    if estilo == "junto":
        return "".join(palabras) if len(palabras) > 1 else None
    if estilo == "tildes":
        con_tilde = [TILDES.get(p, p) for p in palabras]
        return "_".join(con_tilde) if con_tilde != palabras else None
    raise ValueError(estilo)


def _azar(*partes: str) -> random.Random:
    return random.Random(":".join((SEMILLA, *partes)))


def _filas_de(concepto: Concepto) -> list[dict[str, str]]:
    rng = _azar(concepto.id)
    tablas_es, tablas_en = TABLAS[concepto.tablas]
    filas: list[dict[str, str]] = []

    def agregar(tabla: str, columna: str, estilo: str) -> None:
        filas.append(
            {
                "table_name": tabla,
                "column_name": columna,
                "data_type": concepto.tipo,
                "level": concepto.nivel,
                "category": concepto.categoria,
                "concept": concepto.id,
                "context": concepto.contexto,
                "style": estilo,
            }
        )

    for literal in concepto.literales:
        fija, _, literal = literal.rpartition(":")
        agregar(fija or (tablas_es or tablas_en)[0], literal, "auditoria")

    for formas, tablas in ((concepto.es, tablas_es), (concepto.en, tablas_en)):
        for forma in formas:
            # "tabla:forma" fija la tabla cuando la forma solo tiene sentido en una.
            fija, _, forma = forma.rpartition(":")
            palabras = forma.split()
            tabla = fija or rng.choice(tablas)
            prefijo = PREFIJOS.get(tabla, "")
            # Siempre snake_case; la mitad de las veces, además, otro estilo al azar
            # entre los que aplican (el tamaño queda en 1000–1500 filas).
            otros = [e for e in ESTILOS[1:] if _escribir(palabras, e, prefijo)]
            elegidos = ["snake"]
            if otros and rng.random() < PROPORCION_VARIANTES:
                elegidos.append(rng.choice(otros))
            for estilo in elegidos:
                columna = _escribir(palabras, estilo, prefijo)
                assert columna is not None
                otra = tabla if fija or estilo == "prefijo" else rng.choice(tablas)
                agregar(otra, columna, estilo)
    return filas


def _particion() -> dict[str, str]:
    """Desarrollo o prueba por concepto, 70/30 dentro de cada nivel y contexto.

    Todas las filas de un concepto van al mismo lado, para que las variantes de un
    nombre visto en desarrollo no inflen el resultado de prueba. Se estratifica por
    nivel y por contexto (nombre o tabla) para que los dos conjuntos tengan la misma
    mezcla de casos.
    """
    lado: dict[str, str] = {}
    grupos = sorted({(c.nivel, c.contexto) for c in CONCEPTOS})
    for nivel, contexto in grupos:
        ids = sorted(
            (c.id for c in CONCEPTOS if (c.nivel, c.contexto) == (nivel, contexto)),
            key=lambda i: hashlib.sha256(f"{SEMILLA}:{i}".encode()).hexdigest(),
        )
        corte = round(len(ids) * PROPORCION_DESARROLLO)
        for n, i in enumerate(ids):
            lado[i] = "dev" if n < corte else "test"
    return lado


def generar() -> list[dict[str, str]]:
    """Las filas del benchmark, ordenadas; error si una fila tiene dos etiquetas."""
    ids = [c.id for c in CONCEPTOS]
    duplicados = {i for i in ids if ids.count(i) > 1}
    if duplicados:
        raise ValueError(f"Conceptos repetidos: {sorted(duplicados)}")
    desconocidas = {c.categoria for c in CONCEPTOS} - set(NIVEL)
    if desconocidas:
        raise ValueError(f"Categorías sin nivel: {sorted(desconocidas)}")

    lado = _particion()
    por_clave: dict[tuple[str, str], dict[str, str]] = {}
    for concepto in CONCEPTOS:
        for fila in _filas_de(concepto):
            fila["split"] = lado[concepto.id]
            clave = (fila["table_name"], fila["column_name"].lower())
            previa = por_clave.get(clave)
            if previa is None:
                por_clave[clave] = fila
            elif previa["level"] != fila["level"]:
                raise ValueError(
                    f"{clave[0]}.{fila['column_name']}: {previa['concept']} dice "
                    f"{previa['level']} y {fila['concept']} dice {fila['level']}"
                )
    return sorted(
        por_clave.values(),
        key=lambda f: (f["concept"], f["table_name"], f["column_name"]),
    )


def como_csv(filas: list[dict[str, str]]) -> str:
    salida = io.StringIO()
    escritor = csv.DictWriter(salida, fieldnames=COLUMNAS, lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(filas)
    return salida.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="solo comprobar")
    args = parser.parse_args(argv)
    texto = como_csv(generar())
    if args.check:
        actual = DESTINO.read_text(encoding="utf-8") if DESTINO.exists() else ""
        if actual != texto:
            print(
                f"{DESTINO.name} no está al día; regenéralo con "
                "python -m tests.benchmark.generar"
            )
            return 1
        print(f"{DESTINO.name} al día")
        return 0
    DESTINO.write_text(texto, encoding="utf-8", newline="\n")
    print(f"Escrito {DESTINO} ({texto.count(chr(10)) - 1} filas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
