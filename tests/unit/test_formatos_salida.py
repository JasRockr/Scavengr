"""Salidas cuyo contenido debe coincidir con la extensión del archivo.

- N6: `report` solo escribe `.xlsx` o `.json`; con otra extensión falla en vez de
  escribir JSON con otro nombre. Sin openpyxl, `.xlsx` falla en vez de escribir JSON.
- N10: el JSON del diccionario va en UTF-8 sin BOM (RFC 8259).
- N13: `dictionary -o x.xls` escribe un `.xlsx`; se rechaza la extensión `.xls`.
"""

import builtins
import json

import pytest

from scavengr import cli
from scavengr.application import GenerateDictionary, GenerateReport
from scavengr.utils.exceptions import InvalidFormatError
from scavengr.utils.validators import validate_output_format

BOM = b"\xef\xbb\xbf"
DBML = """Table ventas.clientes {
  id int [pk]
  email varchar(255)
}

Table ventas.pedidos {
  id int [pk]
  cliente_id int [ref: > ventas.clientes.id]
}
"""


@pytest.fixture
def dbml(tmp_path):
    path = tmp_path / "esquema.dbml"
    path.write_text(DBML, encoding="utf-8")
    return path


class TestReportExtension:
    """[N6]"""

    @pytest.mark.parametrize("nombre", ["informe.csv", "informe.xls", "informe.txt", "informe"])
    def test_extension_no_soportada_falla_sin_escribir(self, dbml, tmp_path, nombre):
        salida = tmp_path / nombre

        result = GenerateReport().execute(str(dbml), str(salida))

        assert result.success is False
        assert ".xlsx" in result.error_message and ".json" in result.error_message
        assert not salida.exists()

    @pytest.mark.parametrize("nombre", ["informe.json", "informe.JSON"])
    def test_json_es_json(self, dbml, tmp_path, nombre):
        salida = tmp_path / nombre

        result = GenerateReport().execute(str(dbml), str(salida))

        assert result.success is True
        assert result.format == "json"
        json.loads(salida.read_bytes().decode("utf-8"))

    @pytest.mark.parametrize("nombre", ["informe.xlsx", "informe.XLSX"])
    def test_xlsx_es_xlsx(self, dbml, tmp_path, nombre):
        salida = tmp_path / nombre

        result = GenerateReport().execute(str(dbml), str(salida))

        assert result.success is True
        assert salida.read_bytes()[:4] == b"PK\x03\x04"

    def test_xlsx_sin_openpyxl_falla_en_vez_de_escribir_json(self, dbml, tmp_path, monkeypatch):
        importar = builtins.__import__

        def sin_openpyxl(name, *args, **kwargs):
            if name.startswith("openpyxl"):
                raise ImportError("No module named 'openpyxl'")
            return importar(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", sin_openpyxl)
        salida = tmp_path / "informe.xlsx"

        result = GenerateReport().execute(str(dbml), str(salida))

        assert result.success is False
        assert not salida.exists() or salida.read_bytes()[:1] != b"{"

    def test_cli_report_csv(self, dbml, tmp_path, capsys):
        salida = tmp_path / "informe.csv"

        codigo = cli.main(["report", "-i", str(dbml), "-o", str(salida)])
        err = capsys.readouterr().err

        assert codigo == 1
        assert ".xlsx" in err and ".json" in err
        assert not salida.exists()


class TestDictionaryJson:
    """[N10]"""

    def test_json_sin_bom(self, dbml, tmp_path):
        salida = tmp_path / "diccionario.json"

        result = GenerateDictionary().execute(str(dbml), str(salida), "json")

        assert result.success is True
        datos = salida.read_bytes()
        assert not datos.startswith(BOM)
        assert len(json.loads(datos.decode("utf-8"))) == 4

    def test_csv_conserva_bom_para_excel(self, dbml, tmp_path):
        """El BOM en CSV es a propósito: sin él, Excel lee mal los acentos."""
        salida = tmp_path / "diccionario.csv"

        GenerateDictionary().execute(str(dbml), str(salida), "csv")

        assert salida.read_bytes().startswith(BOM)


class TestDictionaryXls:
    """[N13]"""

    def test_xls_se_rechaza(self):
        with pytest.raises(InvalidFormatError, match=".xlsx"):
            validate_output_format("diccionario.xls")

    def test_cli_dictionary_xls(self, dbml, tmp_path, capsys):
        salida = tmp_path / "diccionario.xls"

        codigo = cli.main(["dictionary", "-i", str(dbml), "-o", str(salida)])
        err = capsys.readouterr().err

        assert codigo == 1
        assert ".xlsx" in err
        assert not salida.exists()

    @pytest.mark.parametrize("nombre, formato", [("d.xlsx", "excel"), ("d.csv", "csv"), ("d.json", "json")])
    def test_extensiones_validas(self, nombre, formato):
        assert validate_output_format(nombre) == formato
