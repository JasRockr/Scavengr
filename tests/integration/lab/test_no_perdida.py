"""[C4][M2] Ninguna columna se pierde entre la base, `extract`, el parser y
`dictionary`.

Lo esperado sale del catálogo de cada base: las columnas de las tablas, de las vistas y
de la tabla padre particionada (M2, desde el PR 1d). Se compara el conjunto de
(tabla, columna), no solo cuántas son.
"""

import json

import pytest

from scavengr.application import ExtractMetadata, GenerateDictionary, GenerateReport
from scavengr.config.env_config import EnvConfigManager
from scavengr.infrastructure.parsers import DBMLParser
from tests.unit.fuente_falsa import formateador

pytestmark = pytest.mark.lab

CATALOGO = {
    "postgres": """
        SELECT n.nspname, c.relname, a.attname
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p', 'v')
          AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
    """,
    "mariadb": """
        SELECT c.TABLE_SCHEMA, c.TABLE_NAME, c.COLUMN_NAME
        FROM information_schema.COLUMNS c
        JOIN information_schema.TABLES t
          ON t.TABLE_SCHEMA = c.TABLE_SCHEMA AND t.TABLE_NAME = c.TABLE_NAME
        WHERE c.TABLE_SCHEMA = DATABASE() AND t.TABLE_TYPE IN ('BASE TABLE', 'VIEW')
    """,
    "mssql": """
        SELECT s.name, t.name, c.name
        FROM sys.columns c
        JOIN sys.objects t ON t.object_id = c.object_id AND t.type IN ('U', 'V')
        JOIN sys.schemas s ON s.schema_id = t.schema_id
    """,
}
# Cuántas son en el laboratorio: si cambia, el laboratorio cambió
TOTAL = {"postgres": 38, "mariadb": 14, "mssql": 21}


def _esperado(lab_connect, engine):
    cur = lab_connect(engine, "admin").cursor()
    cur.execute(CATALOGO[engine])
    return {(f"{schema}.{table}", column) for schema, table, column in cur.fetchall()}


def _extraer(lab_env_file, tmp_path, engine, user="admin"):
    config = EnvConfigManager(str(lab_env_file(engine, user))).get_db_config()
    dbml = tmp_path / f"{engine}.dbml"
    result = ExtractMetadata(config).execute(str(dbml))
    assert result.success, result.error_message
    return dbml


def _diccionario(dbml, tmp_path):
    salida = tmp_path / "d.json"
    assert GenerateDictionary().execute(str(dbml), str(salida), "json").success
    return json.loads(salida.read_text(encoding="utf-8"))


@pytest.mark.parametrize("engine", list(CATALOGO))
def test_columnas_extract_igual_dictionary(lab_env_file, lab_connect, tmp_path, engine):
    esperado = _esperado(lab_connect, engine)
    assert len(esperado) == TOTAL[engine]

    dbml = _extraer(lab_env_file, tmp_path, engine)
    parseado = {
        (t.name, c.name)
        for t in DBMLParser(str(dbml)).parse()["tables"]
        for c in t.columns
    }
    assert parseado == esperado

    diccionario = {
        (fila["TABLA"], fila["NOMBRE_DATO"]) for fila in _diccionario(dbml, tmp_path)
    }
    assert diccionario == esperado


def test_lector_pg_tampoco_pierde_columnas(lab_env_file, lab_connect, tmp_path):
    """Con el usuario de solo lectura, las columnas camelCase también llegan al
    diccionario."""
    dbml = _extraer(lab_env_file, tmp_path, "postgres", "lector")
    diccionario = {
        (fila["TABLA"], fila["NOMBRE_DATO"]) for fila in _diccionario(dbml, tmp_path)
    }
    assert diccionario == _esperado(lab_connect, "postgres")


def test_nombres_con_comillas_dbml_valido(dbml_check):
    """Tablas con espacios, columnas camelCase y tipos con espacios: DBML válido
    (C4)."""
    from scavengr.core.entities import Column, DatabaseSchema, Relationship, Table

    clientes = Table(
        name="Clientes",
        schema="dbo",
        columns=[
            Column(name="Id", type="int", is_pk=True, is_nullable=False),
            Column(name="NombreCompleto", type="nvarchar(120)"),
            Column(name="saldo", type="int(10) unsigned"),
        ],
    )
    detalle = Table(
        name="Order Details",
        schema="dbo",
        columns=[
            Column(name="Linea Id", type="int", is_pk=True),
            Column(name="ClienteId", type="int"),
            Column(name="a", type="int"),
            Column(name="b", type="int"),
        ],
    )
    rels = [
        Relationship(
            from_table="dbo.Order Details",
            from_column="ClienteId",
            to_table="dbo.Clientes",
            to_column="Id",
        ),
        Relationship(
            from_table="dbo.Order Details",
            from_column="a",
            to_table="dbo.Clientes",
            to_column="Id",
            columns=["a", "b"],
            ref_columns=["Id", "NombreCompleto"],
        ),
    ]
    schema = DatabaseSchema(
        name="scv",
        tables=[clientes, detalle],
        relationships=rels,
        indexes=[],
        metadata={},
    )

    resultado = dbml_check(formateador(schema, {}).format())
    assert resultado["valid"], resultado["output"]


def test_defaults_sobreviven(lab_env_file, tmp_path):
    """El parser lee los valores por defecto del DBML (N24)."""
    dbml = _extraer(lab_env_file, tmp_path, "postgres")
    tablas = {t.name: t for t in DBMLParser(str(dbml)).parse()["tables"]}
    (saldo,) = [c for c in tablas["public.clientes"].columns if c.name == "saldo"]
    assert saldo.default == "0"


@pytest.mark.parametrize("engine", list(CATALOGO))
def test_diccionario_igual_desde_json_y_desde_dbml(lab_env_file, tmp_path, engine):
    """[A5][D5] ``extract -o x.json`` y ``extract -o x.dbml`` llevan a los mismos
    diccionario e informe: el DBML ya no es el paso intermedio."""
    config = EnvConfigManager(str(lab_env_file(engine, "lector"))).get_db_config()
    salidas = {}
    for extension in ("json", "dbml"):
        entrada = tmp_path / f"esquema.{extension}"
        assert ExtractMetadata(config).execute(str(entrada)).success
        diccionario = tmp_path / f"d_{extension}.json"
        informe = tmp_path / f"r_{extension}.json"
        assert (
            GenerateDictionary().execute(str(entrada), str(diccionario), "json").success
        )
        assert GenerateReport(version="x").execute(str(entrada), str(informe)).success
        salidas[extension] = (
            json.loads(diccionario.read_text(encoding="utf-8")),
            json.loads(informe.read_text(encoding="utf-8"))["analisis"],
        )
    assert salidas["json"] == salidas["dbml"]
    assert len(salidas["json"][0]) == TOTAL[engine]


def test_defaults_y_comentarios_desde_el_catalogo(lab_env_file, tmp_path):
    """[A5] El valor por defecto y el comentario llegan al diccionario desde el
    catálogo JSON, sin pasar por el DBML."""
    config = EnvConfigManager(str(lab_env_file("postgres", "lector"))).get_db_config()
    entrada = tmp_path / "esquema.json"
    assert ExtractMetadata(config).execute(str(entrada)).success
    filas = {(f["TABLA"], f["NOMBRE_DATO"]): f for f in _diccionario(entrada, tmp_path)}
    assert "Default: 0" in filas[("public.clientes", "saldo")]["OBSERVACIONES"]
    assert "Correo de contacto" in filas[("public.clientes", "email")]["DESCRIPCION"]


def test_comentarios_sobreviven(lab_env_file, tmp_path):
    dbml = _extraer(lab_env_file, tmp_path, "postgres")
    (email,) = [
        fila
        for fila in _diccionario(dbml, tmp_path)
        if (fila["TABLA"], fila["NOMBRE_DATO"]) == ("public.clientes", "email")
    ]
    assert "Correo de contacto" in email["DESCRIPCION"]


@pytest.mark.parametrize("engine", list(CATALOGO))
def test_indices_y_comentarios_de_tabla_llegan_a_las_salidas(
    lab_env_file, tmp_path, engine
):
    """[A5] Puerta de la Fase 1, al pie de la letra (gate-reviewer, 27 dic 2026): cada
    índice, restricción UNIQUE y comentario de tabla del catálogo aparece en el
    diccionario (OBSERVACIONES de sus columnas) y en el informe (``estructura``)."""
    from scavengr.catalog import read_catalog_file

    config = EnvConfigManager(str(lab_env_file(engine))).get_db_config()
    entrada = tmp_path / "esquema.json"
    assert ExtractMetadata(config).execute(str(entrada)).success
    catalogo = read_catalog_file(str(entrada))
    observaciones = " ".join(
        f["OBSERVACIONES"] for f in _diccionario(entrada, tmp_path)
    )
    informe = tmp_path / "r.json"
    assert GenerateReport(version="x").execute(str(entrada), str(informe)).success
    estructura = {
        e["tabla"]: e
        for e in json.loads(informe.read_text(encoding="utf-8"))["analisis"][
            "estructura"
        ]
    }

    for tabla in catalogo.tables:
        nombre = f"{tabla.schema_name}.{tabla.name}"
        nombres = {i.name for i in tabla.indexes} | {
            u.name for u in tabla.unique_constraints
        }
        en_informe = {i["nombre"] for i in estructura[nombre]["indices"]}
        assert nombres <= en_informe, (nombre, nombres - en_informe)
        for indice in nombres:
            assert f" {indice} " in observaciones, (nombre, indice)
        if tabla.comment:
            assert estructura[nombre]["comentario"] == tabla.comment
            if tabla.columns:
                assert f"📋 Tabla: {tabla.comment}" in observaciones
