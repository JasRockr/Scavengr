"""[A4] Una FK de una columna hacia sí misma: los motores la aceptan, DBML no.

PostgreSQL, SQL Server y MariaDB permiten `FOREIGN KEY (id) REFERENCES t(id)`, una
restricción que no restringe nada. El parser oficial de DBML rechaza el archivo ("Two
endpoints are the same"). `extract` no la escribe y lo dice en `warnings`; las
jerárquicas
(`jefe_id -> id`) se mantienen.
"""

from unittest import mock

from scavengr.application import ExtractMetadata, ValidateDBML
from scavengr.core.entities import Column, DatabaseSchema, Relationship, Table
from scavengr.infrastructure.formatters import DBMLFormatter


def _scanner(foreign_keys):
    scanner = mock.MagicMock()
    scanner.get_tables.return_value = []
    scanner.get_columns.return_value = [
        ("public", "emp", "id", "int", None, None, "NO", None),
        ("public", "emp", "jefe_id", "int", None, None, "YES", None),
        ("public", "emp", "Id", "int", None, None, "YES", None),
    ]
    scanner.get_primary_keys.return_value = [("public", "emp", "id", 1)]
    scanner.get_foreign_keys.return_value = foreign_keys
    scanner.get_indexes.return_value = []
    scanner.get_visibility_warnings.return_value = []
    scanner.get_security_warnings.return_value = []
    return scanner


def _extraer(tmp_path, foreign_keys):
    config = {
        "type": "postgresql",
        "host": "h",
        "name": "scv",
        "user": "u",
        "password": "p",
    }
    salida = tmp_path / "e.dbml"
    with (
        mock.patch("scavengr.application.extract.create_connector"),
        mock.patch(
            "scavengr.application.extract.create_scanner",
            return_value=_scanner(foreign_keys),
        ),
    ):
        result = ExtractMetadata(config).execute(str(salida))
    assert result.success, result.error_message
    return result, salida


def test_extract_omite_la_fk_y_lo_avisa(tmp_path):
    result, salida = _extraer(
        tmp_path,
        [
            ("fk_misma", "public", "emp", "id", "public", "emp", "id", 1),
            ("fk_jefe", "public", "emp", "jefe_id", "public", "emp", "id", 1),
        ],
    )
    dbml = salida.read_text(encoding="utf-8")

    assert result.relationships_count == 2
    assert "jefe_id int [ref: > public.emp.id]" in dbml
    assert "id int [pk, not null]" in dbml  # sin ref activa hacia sí misma
    assert (
        "// Ref fk_misma: public.emp.id > public.emp.id" in dbml
    )  # pero se ve, comentada
    (aviso,) = [w for w in result.warnings if "fk_misma" in w]
    assert "public.emp" in aviso and "id" in aviso
    assert ValidateDBML().execute(str(salida)).get_errors() == []


def test_distingue_mayusculas(tmp_path):
    """En PostgreSQL `"Id"` e `id` son columnas distintas: esa FK no es hacia sí
    misma."""
    result, _ = _extraer(
        tmp_path, [("fk_id", "public", "emp", "Id", "public", "emp", "id", 1)]
    )
    assert result.relationships_count == 1
    assert not [w for w in result.warnings if "fk_id" in w]


def test_formatter_no_escribe_una_fk_hacia_si_misma():
    """Defensa para quien arma el esquema a mano con la librería."""
    tabla = Table(
        name="emp", schema="s", columns=[Column(name="id", type="int", is_pk=True)]
    )
    rels = [
        Relationship(
            from_table="s.emp", from_column="id", to_table="s.emp", to_column="id"
        )
    ]
    dbml = DBMLFormatter(
        schema=DatabaseSchema(name="x", tables=[tabla], relationships=rels), metadata={}
    ).format()
    activas = [line for line in dbml.splitlines() if not line.lstrip().startswith("//")]
    assert not any("ref:" in line or "Ref:" in line for line in activas)
    assert "// Ref: s.emp.id > s.emp.id" in dbml
