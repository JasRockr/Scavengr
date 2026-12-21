"""[C3][N11][N30] El usuario de solo lectura ve lo mismo que el administrador, o la
extracción lo avisa.

- C3: en PostgreSQL, `lector` no veía ninguna PK (`information_schema` oculta las
  restricciones
  de las tablas de otro dueño) y la extracción terminaba en éxito.
- N11: en SQL Server, sin `VIEW DEFINITION`, `lector` no ve los `default` y nada lo
  decía.
- N30: esos avisos van también comentados en el DBML.
"""

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager

from .expected import FKS, PKS

pytestmark = pytest.mark.lab

ENGINES = list(PKS)


def _extraer(env_file, tmp_path):
    """Esquema de dominio y resultado de `execute` para la misma configuración."""
    config = EnvConfigManager(str(env_file)).get_db_config()
    use_case = ExtractMetadata(config)
    use_case._connect()
    try:
        schema = use_case._normalize_to_domain_entities(
            use_case._extract_raw_metadata()
        )
    finally:
        use_case._disconnect()
    result = ExtractMetadata(config).execute(str(tmp_path / f"{env_file.stem}.dbml"))
    assert result.success, result.error_message
    return schema, result


def _pks(schema):
    pks = {}
    for table in schema.tables:
        columnas = tuple(c.name for c in table.columns if c.is_pk)
        if columnas:
            pks[f"{table.schema}.{table.name}"] = columnas
    return pks


def _fks(schema):
    return {
        (r.from_table, tuple(r.columns), r.to_table, tuple(r.ref_columns))
        for r in schema.relationships
    }


def _columnas(schema):
    return {
        (f"{t.schema}.{t.name}", c.name): (c.type, c.is_nullable, c.default)
        for t in schema.tables
        for c in t.columns
    }


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("user", ["admin", "lector"])
def test_pk_exactas(lab_env_file, tmp_path, engine, user):
    schema, _ = _extraer(lab_env_file(engine, user), tmp_path)
    assert _pks(schema) == PKS[engine]


@pytest.mark.parametrize("engine", ENGINES)
def test_lector_igual_que_admin_o_avisa(lab_env_file, tmp_path, engine):
    admin, _ = _extraer(lab_env_file(engine, "admin"), tmp_path)
    lector, result = _extraer(lab_env_file(engine, "lector"), tmp_path)

    assert _pks(lector) == _pks(admin)
    assert _fks(lector) == _fks(admin) == FKS[engine]

    columnas_admin, columnas_lector = _columnas(admin), _columnas(lector)
    assert set(columnas_lector) == set(columnas_admin)
    distintas = sorted(
        k for k in columnas_admin if columnas_admin[k] != columnas_lector[k]
    )
    avisos = " ".join(result.warnings)
    for tabla, columna in distintas:
        assert f"{tabla}.{columna}" in avisos, (distintas, result.warnings)


@pytest.mark.parametrize("engine", ENGINES)
def test_admin_sin_avisos_de_visibilidad(lab_env_file, tmp_path, engine):
    """El admin lo ve todo (el aviso de que puede escribir es de seguridad, aparte).

    El aviso de objetos que esta versión no extrae (N26) no es de visibilidad: lo
    recibe también el admin, porque el laboratorio tiene vistas y comentarios.
    """
    _, result = _extraer(lab_env_file(engine, "admin"), tmp_path)
    assert [w for w in result.warnings if "no extrae" not in w] == []


def test_mssql_lector_avisa_los_default_ocultos(lab_env_file, tmp_path):
    """[N11] Sin VIEW DEFINITION, el aviso nombra las columnas y el permiso que
    falta."""
    _, result = _extraer(lab_env_file("mssql", "lector"), tmp_path)
    avisos = " ".join(result.warnings)
    assert "VIEW DEFINITION" in avisos
    assert "dbo.clientes.saldo" in avisos and "ventas.pedidos.estado" in avisos


def test_mssql_lector_comenta_los_default_ocultos_en_el_dbml(
    lab_env_file, tmp_path, dbml_check
):
    """[N30] El aviso de los default ocultos va también comentado en el DBML, que sigue
    siendo válido para el parser oficial."""
    _, result = _extraer(lab_env_file("mssql", "lector"), tmp_path)
    with open(result.output_path, encoding="utf-8-sig") as handle:
        dbml = handle.read()
    comentarios = [linea for linea in dbml.splitlines() if linea.startswith("//")]
    assert "// Avisos de visibilidad: este DBML puede estar incompleto." in comentarios
    aviso = next(c for c in comentarios if "VIEW DEFINITION" in c)
    assert "dbo.clientes.saldo" in aviso and "ventas.pedidos.estado" in aviso
    resultado = dbml_check(dbml)
    assert resultado["valid"], resultado["output"]
