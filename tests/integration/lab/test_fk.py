"""[C2][N1][N12] Llaves foráneas exactas: con esquema, una por restricción y en el orden
de sus columnas.

Se compara en tres niveles: el catálogo que arma `extract`, el DBML que se escribe
(validado con @dbml/core) y lo que leen después `validate` y `dictionary`.
"""

import tempfile
from pathlib import Path

import pytest

from scavengr.application import ExtractMetadata, GenerateDictionary, ValidateDBML
from scavengr.config.env_config import EnvConfigManager
from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.infrastructure.parsers import DBMLParser

from .expected import COMPUESTA, FKS

pytestmark = pytest.mark.lab

ENGINES = list(FKS)


def _fk_set(relationships):
    return {
        (
            r.from_table,
            tuple(getattr(r, "columns", None) or [r.from_column]),
            r.to_table,
            tuple(getattr(r, "ref_columns", None) or [r.to_column]),
        )
        for r in relationships
    }


def _fks_del_catalogo(catalog):
    return {
        (
            f"{t.schema_name}.{t.name}",
            tuple(fk.columns),
            f"{fk.referred_schema}.{fk.referred_table}",
            tuple(fk.referred_columns),
        )
        for t in catalog.tables
        for fk in t.foreign_keys
    }


def _extraer(env_file):
    """El catálogo del que `extract` escribe el DBML, sin pasar por el DBML."""
    config = EnvConfigManager(str(env_file)).get_db_config()
    with tempfile.TemporaryDirectory() as tmp:
        result = ExtractMetadata(config).execute(str(Path(tmp) / "e.dbml"))
    assert result.success, result.error_message
    return result.catalog


@pytest.mark.parametrize("engine", ENGINES)
def test_fk_exactas_en_el_catalogo(lab_env_file, engine):
    assert _fks_del_catalogo(_extraer(lab_env_file(engine))) == FKS[engine]


@pytest.mark.parametrize("engine", ENGINES)
def test_compuesta_es_una_sola_fk(lab_env_file, engine):
    catalog = _extraer(lab_env_file(engine))
    origen, destino = COMPUESTA[engine]
    compuestas = [
        fk for fk in _fks_del_catalogo(catalog) if fk[0] == origen and fk[2] == destino
    ]
    assert len(compuestas) == 1, compuestas


@pytest.mark.parametrize("engine", ENGINES)
def test_dbml_de_las_fk_valido_y_completo(lab_env_file, dbml_check, tmp_path, engine):
    """El DBML de tablas y FK (sin índices, que son A2/A3) lo acepta @dbml/core con las
    refs justas, y el parser de Scavengr lee las mismas FK que se escribieron."""
    catalog = _extraer(lab_env_file(engine))
    solo_fk = catalog.model_copy(
        update={
            "tables": [
                t.model_copy(update={"indexes": [], "unique_constraints": []})
                for t in catalog.tables
            ]
        }
    )
    dbml = DBMLFormatter(solo_fk).format()

    resultado = dbml_check(dbml)
    assert resultado["valid"], resultado["output"]
    assert resultado["output"].endswith(f"refs {len(FKS[engine])}"), resultado["output"]

    path = tmp_path / "fk.dbml"
    path.write_text(dbml, encoding="utf-8")
    leido = DBMLParser(str(path)).parse()
    assert _fk_set(leido["relationships"]) == FKS[engine]


@pytest.mark.parametrize("engine", ENGINES)
def test_validate_cuenta_las_relaciones(lab_env_file, tmp_path, engine):
    """[N12] Las FK que el DBML lleva dentro de cada columna también son relaciones."""
    config = EnvConfigManager(str(lab_env_file(engine))).get_db_config()
    salida = tmp_path / "e.dbml"
    assert ExtractMetadata(config).execute(str(salida)).success

    result = ValidateDBML().execute(str(salida))

    assert result.relationships_count == len(FKS[engine])


@pytest.mark.parametrize("engine", ENGINES)
def test_compuesta_llega_al_diccionario(lab_env_file, tmp_path, engine):
    """Las dos columnas de la FK compuesta apuntan, en orden, a las dos columnas de
    destino."""
    config = EnvConfigManager(str(lab_env_file(engine))).get_db_config()
    dbml = tmp_path / "e.dbml"
    assert ExtractMetadata(config).execute(str(dbml)).success
    salida = tmp_path / "d.json"

    assert GenerateDictionary().execute(str(dbml), str(salida), "json").success

    import json

    origen, destino = COMPUESTA[engine]
    filas = {
        f["NOMBRE_DATO"]: f
        for f in json.loads(salida.read_text(encoding="utf-8"))
        if f["TABLA"] == origen
    }
    for columna in ("pedido_id", "linea"):
        assert (filas[columna]["TABLA_MAESTRA"], filas[columna]["CAMPO_MAESTRO"]) == (
            destino,
            columna,
        )
