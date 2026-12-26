"""[N36] Entradas hostiles: ningún lector deja escapar un error que no sea de Scavengr.

Un DBML o un catálogo armado para romper el lector (anidación profunda, cadenas
enormes, bytes nulos, comillas sin cerrar, JSON recursivo) debe terminar en un
resultado o en un ``ScavengrError`` con su mensaje, nunca en un traceback. Además de
los casos a mano, una mutación aleatoria con semilla fija de los DBML y catálogos
dorados: reproducible, sin dependencias nuevas.
"""

import random
from collections.abc import Callable
from pathlib import Path

import pytest

from scavengr.catalog import parse_catalog
from scavengr.core import embedded_catalog
from scavengr.infrastructure.parsers import DBMLParser, read_dbml
from scavengr.infrastructure.parsers.dbml_syntax import check_dbml
from scavengr.utils.exceptions import ScavengrError

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

RAIZ = Path(__file__).resolve().parents[2]
N = 2000

HOSTILES = {
    "corchetes": "Table t {\n id int " + "[" * N + "\n}",
    "llaves": "Table t " + "{" * N,
    "parentesis_en_default": "Table t {\n id int [default: `" + "(" * N + "`]\n}",
    "nota_enorme": "Table t {\n id int [note: '" + "a" * (N * 100) + "']\n}",
    "byte_nulo": "Table t {\n id\x00 int\n}",
    "escape_de_terminal": 'Table "t\x1b[2J" {\n id int\n}',
    "bidi": 'Table "\u202et" {\n id int\n}',
    "comillas_sin_cerrar": "Table t {\n id int [note: '" + "\\'" * N + "\n}",
    "refs_repetidas": "Table t {\n id int\n}\n" + "Ref: t.id > t.id\n" * 200,
    "tabla_sin_fin": "Table t {\n" + " c int\n" * N,
    "solo_marca": embedded_catalog.MARKER + "zz\n// !!!\n",
    "marca_sin_hex": "Table t {\n id int\n}\n\n" + embedded_catalog.MARKER + "\n",
    "sustitutos": "Table t {\n id int [note: '\ud800']\n}",
}


def _parser_propio(tmp_path: Path) -> Callable[[str], object]:
    def leer(texto: str) -> object:
        path = tmp_path / "hostil.dbml"
        path.write_text(texto, encoding="utf-8", errors="surrogatepass")
        return DBMLParser(str(path)).parse()

    return leer


def _sin_fugas(leer: Callable[[str], object], texto: str) -> None:
    try:
        leer(texto)
    except ScavengrError:
        pass


@pytest.mark.parametrize("nombre", sorted(HOSTILES))
@pytest.mark.parametrize("lector", ["read_dbml", "check_dbml", "propio"])
def test_dbml_hostil(nombre, lector, tmp_path):
    leer = {
        "read_dbml": read_dbml,
        "check_dbml": check_dbml,
        "propio": _parser_propio(tmp_path),
    }[lector]
    _sin_fugas(leer, HOSTILES[nombre])


@pytest.mark.parametrize(
    "texto",
    [
        "[" * 100_000 + "]" * 100_000,
        '{"a":' * 100_000 + "1" + "}" * 100_000,
        "\x00",
        '{"schema_version": "scavengr.catalog/v1", "tables": "' + "x" * 10**6 + '"}',
    ],
    ids=["lista_profunda", "objeto_profundo", "nulo", "cadena_enorme"],
)
def test_catalogo_hostil(texto):
    with pytest.raises(ScavengrError):
        parse_catalog(texto)


ALFABETO = "{}[]()<>-:;,.'\"`\\\n\t \x00\x1b#/*=|~abcRefTablenotepk"


def _mutar(rnd: random.Random, texto: str) -> str:
    letras = list(texto)
    for _ in range(rnd.randint(1, 8)):
        i = rnd.randrange(len(letras) + 1)
        operacion = rnd.random()
        if operacion < 0.4 and letras:
            del letras[min(i, len(letras) - 1)]
        elif operacion < 0.8:
            letras.insert(i, rnd.choice(ALFABETO))
        else:
            j = rnd.randrange(len(letras) + 1)
            letras[i:i] = letras[j : j + rnd.randint(1, 40)]
    return "".join(letras)


@pytest.mark.parametrize("semilla", range(4))
def test_mutaciones_de_los_dorados(semilla, tmp_path):
    rnd = random.Random(semilla)
    dbml = sorted((RAIZ / "tests/fixtures/dbml_lab").glob("*.dbml"))
    catalogos = sorted((RAIZ / "tests/fixtures/catalog").glob("*.json"))
    assert dbml and catalogos
    fuentes = [p.read_text(encoding="utf-8") for p in dbml]
    jsons = [p.read_text(encoding="utf-8") for p in catalogos]
    propio = _parser_propio(tmp_path)
    for _ in range(50):
        base = rnd.choice(fuentes)
        if rnd.random() < 0.6:  # sin el bloque, para que lea pydbml
            base = base.split("\n" + embedded_catalog.MARKER)[0]
        texto = _mutar(rnd, base)
        for leer in (read_dbml, check_dbml, propio):
            _sin_fugas(leer, texto)
        _sin_fugas(parse_catalog, _mutar(rnd, rnd.choice(jsons)))
