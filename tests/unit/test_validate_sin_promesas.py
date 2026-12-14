"""``validate`` no promete arreglos que no hace (PR 10f, auditoría del 14 dic 2026).

Avisaba, en tablas "de PostgreSQL", que un identificador camelCase "sera escapado
automaticamente" y que un tipo con espacios "sera normalizado automaticamente".
``validate`` lee un DBML que ya existe: no genera ni escapa ni normaliza nada, y un
nombre camelCase entre comillas o un tipo entre comillas son DBML válido. Son
``extract`` y el formatter los que escapan y normalizan al escribir.
"""

import logging

import pytest

from scavengr import cli
from scavengr.application.validate import ValidateDBML

DBML = """Table public.t {
  id int [pk]
  "ValidoDesde" "timestamp without time zone"
  "FechaModificacion" timestamp
}
"""


@pytest.fixture
def archivo(tmp_path):
    ruta = tmp_path / "camel.dbml"
    ruta.write_text(DBML, encoding="utf-8")
    return ruta


@pytest.fixture(autouse=True)
def logging_limpio():
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def test_un_dbml_valido_con_camelcase_no_tiene_avisos(archivo):
    resultado = ValidateDBML().execute(str(archivo))
    assert resultado.is_valid
    assert resultado.get_warnings() == []


def test_la_cli_no_promete_arreglos(archivo, capsys):
    assert cli.main(["validate", "-i", str(archivo)]) == 0
    salida = capsys.readouterr()
    texto = (salida.out + salida.err).lower()
    assert "automatic" not in texto
    assert "advertencia" not in texto
    assert "DBML válido" in salida.out
