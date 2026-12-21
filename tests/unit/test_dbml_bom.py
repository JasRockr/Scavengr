"""[N27] Un DBML con BOM (Windows PowerShell 5.1, algunos editores) se lee igual que sin
él.

Antes, el BOM delante de `Table` hacía que no se reconociera ninguna tabla: `validate`
lo daba por válido con 0 tablas y `dictionary` salía vacío, sin error.
"""

from scavengr.application import GenerateDictionary, ValidateDBML
from scavengr.infrastructure.parsers import DBMLParser

DBML = "Table ventas.pedidos {\n  id bigint [pk]\n  estado varchar(20)\n}\n"


def _con_bom(tmp_path, texto):
    path = tmp_path / "bom.dbml"
    path.write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    return path


def test_parser_lee_las_tablas(tmp_path):
    (tabla,) = DBMLParser(str(_con_bom(tmp_path, DBML))).parse()["tables"]
    assert tabla.name == "ventas.pedidos" and [c.name for c in tabla.columns] == [
        "id",
        "estado",
    ]


def test_validate_y_dictionary(tmp_path):
    path = _con_bom(tmp_path, DBML)
    assert ValidateDBML().execute(str(path)).tables_count == 1
    assert (
        GenerateDictionary()
        .execute(str(path), str(tmp_path / "d.json"), "json")
        .entries_count
        == 2
    )


def test_error_de_sintaxis_en_su_linea(tmp_path):
    path = _con_bom(
        tmp_path, "Table ventas.pedidos {\n  id bigint [pk\n  estado varchar(20)\n}\n"
    )
    (error,) = ValidateDBML().execute(str(path)).get_errors()
    assert (error.line, error.column) == (3, 3)
