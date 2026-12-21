"""Mensajes de la CLI correctos (PR 10f, auditoría del 14 dic 2026).

- ``dictionary`` con un archivo que no existe decía "Entrada no encontrado";
  ``validate``
  dice "Archivo DBML no encontrado". Con un archivo vacío, "esta vacio" sin tildes.
- Los resúmenes decían "1 tablas", "1 columnas", "1 relaciones" y "1 entradas".
- ``init`` hablaba de usted ("Edite… Ejecute") y el resto de la CLI tutea.
"""

import logging
from unittest import mock

import pytest

from scavengr import cli
from scavengr.application import ExtractionResult

UNA_TABLA = "Table public.t {\n  id int [pk]\n}\n"


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    for var in [
        k for k in __import__("os").environ if k.startswith(("DB_", "SOURCE_"))
    ]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def _ejecutar(capsys, *argv):
    codigo = cli.main(list(argv))
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


def test_dictionary_sin_archivo_dice_que_es_el_dbml(capsys):
    codigo, _, err = _ejecutar(
        capsys, "dictionary", "-i", "no-existe.dbml", "-o", "d.json"
    )
    assert codigo == 1
    assert "Archivo DBML no encontrado: no-existe.dbml" in err
    assert "Entrada" not in err


def test_dictionary_con_archivo_vacio_con_tildes(capsys, tmp_path):
    (tmp_path / "vacio.dbml").write_text("", encoding="utf-8")
    codigo, _, err = _ejecutar(capsys, "dictionary", "-i", "vacio.dbml", "-o", "d.json")
    assert codigo == 1
    assert "está vacío" in err


@pytest.fixture
def una_tabla(tmp_path):
    (tmp_path / "uno.dbml").write_text(UNA_TABLA, encoding="utf-8")
    return "uno.dbml"


def test_validate_en_singular(capsys, una_tabla):
    _, out, _ = _ejecutar(capsys, "validate", "-i", una_tabla)
    assert "(1 tabla, 0 relaciones)" in out


def test_dictionary_en_singular(capsys, una_tabla):
    _, out, _ = _ejecutar(capsys, "dictionary", "-i", una_tabla, "-o", "d.json")
    assert "(1 entrada, JSON," in out


def test_report_en_singular(capsys, una_tabla):
    _, out, _ = _ejecutar(capsys, "report", "-i", una_tabla, "-o", "i.json")
    assert "1 tabla, 1 columna," in out


def test_extract_en_singular(capsys, monkeypatch):
    resultado = ExtractionResult(
        success=True,
        output_path="e.dbml",
        tables_count=1,
        columns_count=1,
        relationships_count=1,
        file_size=1,
        read_only_session=True,
    )
    monkeypatch.setattr(
        "scavengr.config.env_config.EnvConfigManager.validate_config",
        lambda self: {"valid": True, "issues": [], "warnings": []},
    )
    monkeypatch.setattr(
        "scavengr.config.env_config.EnvConfigManager.get_db_config",
        lambda self: {
            "type": "postgresql",
            "host": "h",
            "port": 5432,
            "name": "n",
            "user": "u",
            "password": "p",
        },
    )
    with mock.patch("scavengr.application.ExtractMetadata") as uso:
        uso.return_value.execute.return_value = resultado
        _, out, _ = _ejecutar(capsys, "extract", "-o", "e.dbml")
    assert "(1 tabla, 1 columna, 1 relación, 1 byte)" in out


def test_init_tutea(capsys):
    _, out, _ = _ejecutar(capsys, "init")
    assert "Edita" in out and "Ejecuta: scavengr extract" in out
    for usted in ("Edite", "Configure sus", "Ejecute"):
        assert usted not in out
