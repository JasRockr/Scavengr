"""[A4] Una FK de una columna hacia sí misma: los motores la aceptan, DBML no.

PostgreSQL, SQL Server y MariaDB permiten `FOREIGN KEY (id) REFERENCES t(id)`, una
restricción que no restringe nada. El parser oficial de DBML rechaza el archivo ("Two
endpoints are the same"). `extract` no la escribe y lo dice en `warnings`; las
jerárquicas
(`jefe_id -> id`) se mantienen.
"""

from scavengr.application import ExtractMetadata, ValidateDBML
from scavengr.core.entities import Column, DatabaseSchema, Relationship, Table
from scavengr.infrastructure.formatters import DBMLFormatter
from tests.unit.fuente_falsa import catalogo, col, fk, fuente, tabla


def _extraer(tmp_path, foreign_keys):
    config = {
        "type": "postgresql",
        "host": "h",
        "name": "scv",
        "user": "u",
        "password": "p",
    }
    emp = tabla(
        "public",
        "emp",
        [col("id", "int", nullable=False), col("jefe_id", "int"), col("Id", "int")],
        pk=["id"],
        fks=foreign_keys,
    )
    salida = tmp_path / "e.dbml"
    with fuente(catalogo(emp)):
        result = ExtractMetadata(config).execute(str(salida))
    assert result.success, result.error_message
    return result, salida


def test_extract_omite_la_fk_y_lo_avisa(tmp_path):
    result, salida = _extraer(
        tmp_path,
        [
            fk(["id"], "public", "emp", ["id"], "fk_misma"),
            fk(["jefe_id"], "public", "emp", ["id"], "fk_jefe"),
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
    result, _ = _extraer(tmp_path, [fk(["Id"], "public", "emp", ["id"], "fk_id")])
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
