"""Los ejemplos de los docstrings son ciertos (PR 10f, auditoría del 14 dic 2026).

Al ejecutarlos aparecieron resultados falsos: ``QualityCriteriaService`` prometía una
línea que no salía, ``get_regex_description`` devolvía vacío donde el ejemplo decía
"Código de barras", y ``StatisticsAnalyzerService`` leía una clave que no existe. Esta
prueba ejecuta todos los ejemplos del paquete; un ejemplo que deje de ser cierto la
rompe. Los que necesitan una base, archivos, la caché del usuario o la consola llevan
``# doctest: +SKIP`` (son ilustrativos y lo dicen).
"""

import doctest
import importlib
import pkgutil

import pytest

import scavengr
from scavengr.core.entities import Column, DatabaseSchema, Index, Relationship, Table

MODULOS = sorted(
    m.name
    for m in pkgutil.walk_packages(scavengr.__path__, "scavengr.")
    if not m.name.endswith("_version")
)
ENTIDADES = {
    "Column": Column,
    "Table": Table,
    "Relationship": Relationship,
    "Index": Index,
    "DatabaseSchema": DatabaseSchema,
}


@pytest.mark.parametrize("nombre", MODULOS)
def test_ejemplos(nombre, tmp_path, monkeypatch):
    # Por si un ejemplo escribe algo: en una carpeta temporal, nunca en el repositorio
    monkeypatch.chdir(tmp_path)
    modulo = importlib.import_module(nombre)
    globs = {**vars(modulo), **ENTIDADES}
    resultado = doctest.testmod(
        modulo,
        globs=globs,
        optionflags=doctest.ELLIPSIS | doctest.NORMALIZE_WHITESPACE,
        report=True,
    )
    assert resultado.failed == 0, f"{resultado.failed} ejemplos de {nombre} fallan"


def test_hay_ejemplos_que_se_ejecutan():
    # Que la prueba no pase por saltar todo: los servicios tienen ejemplos reales
    ejecutados = sum(
        len([e for e in t.examples if not e.options.get(doctest.SKIP)])
        for t in doctest.DocTestFinder().find(
            importlib.import_module("scavengr.core.services")
        )
    )
    assert ejecutados >= 50
