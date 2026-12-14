"""[N28] Las salidas de texto de Scavengr son las mismas en Windows, Linux y macOS.

Antes se escribían en modo texto sin fijar el fin de línea: en Windows cada línea
terminaba en CRLF. El mismo esquema daba un DBML de otro tamaño en cada sistema, y en
git aparecía como distinto. Ahora DBML, JSON y .env se escriben con LF en todos. El CSV
del diccionario sigue con CRLF en todos, como pide el estándar CSV (RFC 4180).
"""

import argparse
from unittest import mock

from scavengr.application import ExtractMetadata, GenerateDictionary, GenerateReport
from scavengr.core.entities import Column, DatabaseSchema, Table
from scavengr.infrastructure.cache import MetadataCache
from scavengr.infrastructure.formatters import DBMLFormatter

DBML = "Table s.t {\n  id int [pk]\n  email varchar(100)\n}\n"


def _sin_crlf(path, varias_lineas=True):
    datos = path.read_bytes()
    assert b"\r\n" not in datos, f"{path.name} tiene CRLF"
    assert b"\n" in datos or not varias_lineas


def test_extract_escribe_el_dbml_con_lf(tmp_path):
    scanner = mock.MagicMock()
    scanner.get_columns.return_value = [("s", "t", "id", "int", None, None, "NO", None)]
    scanner.get_primary_keys.return_value = [("s", "t", "id", 1)]
    scanner.get_foreign_keys.return_value = []
    scanner.get_indexes.return_value = []
    scanner.get_visibility_warnings.return_value = []
    scanner.get_security_warnings.return_value = []
    scanner.get_unextracted_objects.return_value = []
    config = {
        "type": "postgresql",
        "host": "h",
        "name": "scv",
        "user": "u",
        "password": "p",
    }
    with (
        mock.patch("scavengr.application.extract.create_connector"),
        mock.patch("scavengr.application.extract.create_scanner", return_value=scanner),
    ):
        assert ExtractMetadata(config).execute(str(tmp_path / "e.dbml")).success
    _sin_crlf(tmp_path / "e.dbml")


def test_formatter_save_to_file_con_lf(tmp_path):
    tabla = Table(
        name="t", schema="s", columns=[Column(name="id", type="int", is_pk=True)]
    )
    DBMLFormatter(schema=DatabaseSchema(name="x", tables=[tabla])).save_to_file(
        str(tmp_path / "f.dbml")
    )
    _sin_crlf(tmp_path / "f.dbml")


def test_diccionario_e_informe_json_con_lf(tmp_path):
    dbml = tmp_path / "e.dbml"
    dbml.write_bytes(DBML.encode("utf-8"))
    assert (
        GenerateDictionary()
        .execute(str(dbml), str(tmp_path / "d.json"), "json")
        .success
    )
    assert GenerateReport().execute(str(dbml), str(tmp_path / "r.json")).success
    _sin_crlf(tmp_path / "d.json")
    _sin_crlf(tmp_path / "r.json")


def test_csv_del_diccionario_sigue_el_estandar(tmp_path):
    dbml = tmp_path / "e.dbml"
    dbml.write_bytes(DBML.encode("utf-8"))
    assert (
        GenerateDictionary().execute(str(dbml), str(tmp_path / "d.csv"), "csv").success
    )
    datos = (tmp_path / "d.csv").read_bytes()
    # Cada registro termina en CRLF en todos los sistemas; los saltos dentro de un
    # valor entre comillas (criterios de calidad) van tal cual, como permite el estándar
    cabecera = datos.split(b"\n", 1)[0]
    assert cabecera.endswith(b"\r") and datos.endswith(b"\r\n")


def test_init_y_cache_con_lf(tmp_path, monkeypatch):
    from scavengr.cli import ScavengrCLI

    monkeypatch.chdir(tmp_path)
    assert ScavengrCLI().init_command(argparse.Namespace(global_config=False))
    _sin_crlf(tmp_path / ".env")

    cache = MetadataCache(cache_dir=str(tmp_path / "cache"))
    cache.save(
        {"type": "postgresql", "host": "h", "name": "scv", "user": "u"},
        {"columns": [["a", "b"]]},
    )
    (entrada,) = (tmp_path / "cache").glob("*.json")
    _sin_crlf(entrada, varias_lineas=False)  # la caché es JSON en una línea
