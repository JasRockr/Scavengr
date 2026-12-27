"""Un programa que usa Scavengr solo con su API pública, revisado con mypy --strict.

No se ejecuta: ``tests/unit/test_api_tipada.py`` lo pasa por ``mypy --strict`` para
probar que ``py.typed`` llega y que la fachada tiene tipos completos.
"""

import warnings
from pathlib import Path

import scavengr as sg


def documentar(env_file: Path, salida: Path) -> list[str]:
    """Escanea, exporta y devuelve los avisos, como lo haría un pipeline."""
    avisos: list[str] = []
    with warnings.catch_warnings(record=True) as riesgos:
        warnings.simplefilter("always", sg.ScavengrSecurityWarning)
        catalogo: sg.Catalog = sg.scan(env_file=env_file)
    avisos.extend(str(r.message) for r in riesgos)

    aviso: sg.CatalogWarning
    for aviso in catalogo.warnings:
        avisos.append(f"{aviso.code}: {aviso.message}")

    dbml: sg.ExportResult = sg.export(catalogo, salida / "esquema.dbml")
    json_: sg.ExportResult = sg.export(catalogo, salida / "esquema.json")
    avisos.extend(dbml.warnings + json_.warnings)

    diccionario: sg.DictionaryResult = sg.dictionary(catalogo, salida / "d.xlsx")
    informe: sg.ReportResult = sg.report(json_.path, salida / "informe.json")
    avisos.extend(diccionario.warnings + informe.warnings)

    otro: sg.Catalog = sg.load(dbml.path)
    tablas: int = len(otro.tables)
    avisos.append(f"{tablas} tablas, calidad {informe.quality_score}")
    return avisos


def con_url(url: str) -> int:
    try:
        return len(sg.scan(url, progress=print).tables)
    except sg.ScavengrError as error:
        print(error)
        return 0


VERSION: str = sg.__version__
