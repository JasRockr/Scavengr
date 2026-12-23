"""[N19–N26] Contra bases reales: lo que no se extrae o DBML no admite se ve y se avisa.

Los objetos de prueba de PostgreSQL viven en un esquema propio (`prueba_n2x`) que se
borra
al terminar, pase lo que pase: los scripts del laboratorio no cambian.
"""

import pytest

from scavengr.application import ExtractMetadata, ValidateDBML
from scavengr.config.env_config import EnvConfigManager

pytestmark = pytest.mark.lab


def _extraer(lab_env_file, tmp_path, engine, user="admin"):
    config = EnvConfigManager(str(lab_env_file(engine, user))).get_db_config()
    salida = tmp_path / f"{engine}.dbml"
    result = ExtractMetadata(config).execute(str(salida))
    assert result.success, result.error_message
    return result, salida


def _aviso(result, *partes):
    encontrados = [w for w in result.warnings if all(p in w for p in partes)]
    assert encontrados, result.warnings
    return encontrados[0]


def _bloque(dbml, tabla):
    return dbml.split(f"Table {tabla} {{", 1)[1].split("\n}", 1)[0]


@pytest.mark.parametrize("user", ["admin", "lector"])
def test_pg_escribe_vista_particionada_y_comentarios(
    lab_env_file, tmp_path, dbml_check, user
):
    """[N26][M2] La vista, la tabla particionada y los comentarios van en el DBML
    (PR 1d): ya no se listan como no extraídos."""
    result, salida = _extraer(lab_env_file, tmp_path, "postgres", user)
    assert not [w for w in result.warnings if "no extrae" in w], result.warnings
    dbml = salida.read_text(encoding="utf-8")
    assert "Objetos de la base que esta versión no extrae" not in dbml
    assert "Note: 'Vista en la base'" in _bloque(dbml, "ventas.v_resumen")
    assert "Note: 'Tabla particionada'" in _bloque(dbml, "public.eventos")
    assert "Note: 'Partición de public.eventos'" in _bloque(dbml, "public.eventos_2026")
    clientes = _bloque(dbml, "public.clientes")
    assert "Note: 'Maestro de clientes'" in clientes
    assert "[not null, note: 'Correo de contacto']" in clientes
    assert dbml_check(dbml)["valid"]


@pytest.mark.parametrize(
    "engine, tabla", [("mariadb", "scv.clientes"), ("mssql", "dbo.clientes")]
)
def test_comentario_de_tabla_en_el_dbml(lab_env_file, tmp_path, engine, tabla):
    result, salida = _extraer(lab_env_file, tmp_path, engine)
    assert not [w for w in result.warnings if "comentario" in w], result.warnings
    dbml = salida.read_text(encoding="utf-8")
    assert "Note: 'Maestro de clientes'" in _bloque(dbml, tabla)


@pytest.fixture
def objetos_raros(lab_connect):
    conn = lab_connect("postgres", "admin")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("DROP SCHEMA IF EXISTS prueba_n2x CASCADE")
    cur.execute("CREATE SCHEMA prueba_n2x")
    cur.execute("CREATE TABLE prueba_n2x.vacia ()")
    cur.execute(
        'CREATE TABLE prueba_n2x.t (id int PRIMARY KEY, tags text[], "raro""nombre" '
        "int, "
        "s text DEFAULT 'a`b')"
    )
    cur.execute("CREATE INDEX ix_gin ON prueba_n2x.t USING gin (tags)")
    try:
        yield
    finally:
        cur.execute("DROP SCHEMA prueba_n2x CASCADE")


def test_pg_objetos_que_dbml_no_admite(
    objetos_raros, lab_env_file, tmp_path, dbml_check
):
    result, salida = _extraer(lab_env_file, tmp_path, "postgres")
    dbml = salida.read_text(encoding="utf-8")

    assert "//   tabla sin columnas: prueba_n2x.vacia" in dbml  # N20
    assert "(tags) [name: 'ix_gin', note: 'tipo en la base: gin']" in dbml  # N21
    assert "default en la base: 'a`b'::text" in dbml  # N22
    _aviso(result, "prueba_n2x.t.s", "comilla invertida")
    assert (
        "\"raro'nombre\" integer [note: 'nombre en la base: raro\"nombre']" in dbml
    )  # N23
    _aviso(result, 'raro"nombre', "comillas dobles")

    assert dbml_check(dbml)["valid"]
    assert ValidateDBML().execute(str(salida)).get_errors() == []
