"""[A4] `validate` coincide con el parser oficial de DBML (`@dbml/core`).

Corpus en `tests/fixtures/dbml/`: `invalidos/` son archivos que `@dbml/core` rechaza
(los
`v004_*` son DBML reales que generaba la 0.0.4 contra el laboratorio) y `validos/`,
archivos
que acepta. `tests/integration/lab/test_validate_dorado.py` comprueba esas etiquetas con
el
parser oficial.
"""

from pathlib import Path

import pytest

from scavengr.application import ValidateDBML

CORPUS = Path(__file__).parent.parent / "fixtures" / "dbml"
INVALIDOS = sorted((CORPUS / "invalidos").glob("*.dbml"))
VALIDOS = sorted((CORPUS / "validos").glob("*.dbml"))


def _errores(path):
    return [issue.message for issue in ValidateDBML().execute(str(path)).get_errors()]


def test_hay_corpus():
    assert len(INVALIDOS) >= 16 and len(VALIDOS) >= 7


@pytest.mark.parametrize("path", INVALIDOS, ids=lambda p: p.stem)
def test_invalidos_dan_error(path):
    result = ValidateDBML().execute(str(path))
    assert not result.is_valid
    assert result.get_errors()


@pytest.mark.parametrize("path", VALIDOS, ids=lambda p: p.stem)
def test_validos_sin_errores(path):
    assert _errores(path) == []


@pytest.mark.parametrize(
    "archivo, esperado",
    [
        ("indice_columna_inexistente", ["s.t", "'b'"]),
        ("indice_vacio", ["s.t", "sin columnas"]),
        ("columna_duplicada", ["s.t", "'a'", "duplicada"]),
        ("tabla_duplicada", ["s.t", "duplicada"]),
        ("tabla_sin_columnas", ["s.vacia", "sin columnas"]),
        ("ref_por_nombre_corto", ["public.clientes"]),
        ("ref_tabla_inexistente", ["s.nada"]),
        ("ref_columna_inexistente", ["s.u.zz"]),
        ("v004_mssql_sa", ["dbo.clientes", "'codigo'"]),
        ("ref_a_la_misma_columna", ["s.emp.id", "misma columna"]),
    ],
)
def test_mensajes_nombran_la_tabla_y_la_columna(archivo, esperado):
    errores = _errores(CORPUS / "invalidos" / f"{archivo}.dbml")
    assert any(all(parte in error for parte in esperado) for error in errores), errores


def test_error_de_sintaxis_con_linea_y_columna():
    (error,) = (
        ValidateDBML()
        .execute(str(CORPUS / "invalidos" / "corchete_sin_cerrar.dbml"))
        .get_errors()
    )
    assert (error.line, error.column) == (3, 1)
    assert error.message.startswith("Sintaxis DBML inválida: ")


def test_informa_todos_los_errores_no_solo_el_primero():
    errores = _errores(CORPUS / "invalidos" / "varios_errores.dbml")
    assert len(errores) == 2
    assert any("duplicada" in e for e in errores) and any("'zz'" in e for e in errores)


def test_sin_esquema_es_public():
    """En DBML, una tabla o ref sin esquema es de `public`, como en el parser
    oficial."""
    assert _errores(CORPUS / "validos" / "sin_esquema.dbml") == []


def test_cli_muestra_linea_y_columna(capsys):
    from scavengr.cli import main

    codigo = main(
        ["validate", "-i", str(CORPUS / "invalidos" / "corchete_sin_cerrar.dbml")]
    )

    assert codigo == 1
    assert "Línea 3, columna 1: Sintaxis DBML inválida: " in capsys.readouterr().err
