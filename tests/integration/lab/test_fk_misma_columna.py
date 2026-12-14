"""[A4] Una FK de una columna hacia sí misma, creada en PostgreSQL real.

El motor la acepta y DBML no. La tabla vive en un esquema propio de esta prueba
(`prueba_a4`) y se borra al terminar, pase lo que pase: los scripts del laboratorio no
cambian.
"""

import pytest

from scavengr.application import ExtractMetadata, ValidateDBML
from scavengr.config.env_config import EnvConfigManager

pytestmark = pytest.mark.lab


@pytest.fixture
def fk_misma_columna(lab_connect):
    conn = lab_connect("postgres", "admin")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("DROP SCHEMA IF EXISTS prueba_a4 CASCADE")
    cur.execute("CREATE SCHEMA prueba_a4")
    cur.execute(
        "CREATE TABLE prueba_a4.emp (id int PRIMARY KEY, "
        "jefe_id int REFERENCES prueba_a4.emp(id), "
        "CONSTRAINT fk_misma FOREIGN KEY (id) REFERENCES prueba_a4.emp(id))"
    )
    try:
        yield
    finally:
        cur.execute("DROP SCHEMA prueba_a4 CASCADE")


def test_extract_omite_la_fk_avisa_y_el_dbml_es_valido(
    fk_misma_columna, lab_env_file, tmp_path, dbml_check
):
    config = EnvConfigManager(str(lab_env_file("postgres"))).get_db_config()
    salida = tmp_path / "pg.dbml"
    result = ExtractMetadata(config).execute(str(salida))
    assert result.success, result.error_message

    assert any("fk_misma" in w and "prueba_a4.emp" in w for w in result.warnings), (
        result.warnings
    )
    dbml = salida.read_text(encoding="utf-8")
    assert "jefe_id integer [ref: > prueba_a4.emp.id]" in dbml
    assert "// Ref fk_misma: prueba_a4.emp.id > prueba_a4.emp.id" in dbml
    assert dbml_check(dbml)["valid"]
    assert ValidateDBML().execute(str(salida)).get_errors() == []
