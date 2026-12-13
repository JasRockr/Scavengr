"""[A2] Cada índice aparece solo en su tabla, identificada por (schema, table).

Lo esperado sale del catálogo de cada base (no de una lista fija: SQL Server genera los
nombres de sus restricciones). Las PK no se listan como índices: el DBML ya las marca con
`[pk]`.
"""

import re

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager

pytestmark = pytest.mark.lab

# (schema, table, index) de los índices que no son la PK
CATALOGO = {
    "postgres": """
        SELECT n.nspname, t.relname, i.relname
        FROM pg_index ix
        JOIN pg_class i ON i.oid = ix.indexrelid
        JOIN pg_class t ON t.oid = ix.indrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relkind = 'r' AND NOT ix.indisprimary
          AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
    """,
    "mssql": """
        SELECT s.name, t.name, i.name
        FROM sys.indexes i
        JOIN sys.tables t ON t.object_id = i.object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE i.index_id > 0 AND i.is_primary_key = 0 AND i.name IS NOT NULL
    """,
    "mariadb": """
        SELECT DISTINCT TABLE_SCHEMA, TABLE_NAME, INDEX_NAME
        FROM INFORMATION_SCHEMA.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND INDEX_NAME <> 'PRIMARY'
    """,
}
PKS = {
    "mssql": """
        SELECT i.name FROM sys.indexes i WHERE i.is_primary_key = 1
    """,
}


def _esperado(lab_connect, engine):
    cur = lab_connect(engine, "admin").cursor()
    cur.execute(CATALOGO[engine])
    return {(f"{schema}.{table}", name) for schema, table, name in cur.fetchall()}


def _en_el_dbml(dbml):
    """(tabla, índice) según el bloque `indexes` de cada tabla del DBML."""
    pares = set()
    for bloque in re.finditer(r"^Table ([\w\.\"]+) \{(.*?)^\}", dbml, re.M | re.S):
        tabla = bloque.group(1).replace('"', "")
        for nombre in re.findall(r"name: '([^']+)'", bloque.group(2)):
            pares.add((tabla, nombre))
    return pares


def _extraer(lab_env_file, tmp_path, engine):
    config = EnvConfigManager(str(lab_env_file(engine))).get_db_config()
    salida = tmp_path / f"{engine}.dbml"
    result = ExtractMetadata(config).execute(str(salida))
    assert result.success, result.error_message
    return salida.read_text(encoding="utf-8")


@pytest.mark.parametrize("engine", list(CATALOGO))
def test_cada_indice_en_su_tabla(lab_env_file, lab_connect, tmp_path, engine):
    assert _en_el_dbml(_extraer(lab_env_file, tmp_path, engine)) == _esperado(lab_connect, engine)


def test_mssql_las_pk_no_se_listan_como_indices(lab_env_file, lab_connect, tmp_path):
    cur = lab_connect("mssql", "admin").cursor()
    cur.execute(PKS["mssql"])
    pks = {row[0] for row in cur.fetchall()}
    nombres = {nombre for _, nombre in _en_el_dbml(_extraer(lab_env_file, tmp_path, "mssql"))}

    assert pks and not (pks & nombres)


def test_mssql_dbml_valido(lab_env_file, tmp_path, dbml_check):
    """Con los índices en su tabla, el DBML de SQL Server es válido para el parser oficial."""
    resultado = dbml_check(_extraer(lab_env_file, tmp_path, "mssql"))
    assert resultado["valid"], resultado["output"]
