"""Scavengr como librería: escanea una base y exporta el DBML y el catálogo JSON.

Uso: python examples/demo.py lector.env  (sin argumento, la configuración de la CLI)
"""

import sys

import scavengr as sg

catalogo = sg.scan(env_file=sys.argv[1] if len(sys.argv) > 1 else None)
fuente = catalogo.source
print(f"{fuente.engine} {fuente.database}: {len(catalogo.tables)} tablas")
for aviso in catalogo.warnings:
    print(f"Aviso [{aviso.code}]: {aviso.message}")
for ruta in ("esquema.dbml", "esquema.json"):
    salida = sg.export(catalogo, ruta)
    print(f"{salida.path}: {salida.format}, {salida.file_size} bytes")
