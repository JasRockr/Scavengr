"""Muestreo contra el laboratorio, con el usuario de solo lectura (PR 2e) [C5].

El laboratorio no tiene filas: cada prueba crea, con el usuario admin, un esquema
temporal con datos sintéticos y lo borra al terminar (los scripts del laboratorio no
cambian). En él:

- ``tarjetas``: el lector puede leerla; trae números que pasan Luhn, correos y NIT.
- ``secreta``: el lector no tiene SELECT; el muestreo la avisa y sigue.
- ``lenta`` (PostgreSQL y MariaDB): una vista que tarda más que el tiempo límite.

Ningún valor sembrado puede aparecer en el catálogo, la salida ni los logs.
"""

from __future__ import annotations

import json
import logging

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager
from scavengr.sampling import SampleOptions

pytestmark = pytest.mark.lab

TARJETAS = [
    "4111111111111111",
    "5500000000000004",
    "6011000000000004",
    "4012888888881881",
    "4242424242424242",
    "5105105105105100",
]
CORREOS = [
    "ana@ejemplo.co",
    "luis@correo.com",
    "maria@dominio.org",
    "pepe@empresa.co",
    "zoe@mail.net",
    "juan@site.io",
]
NITS = [
    "900123456-8",
    "800197268-4",
    "890903938-8",
    "860002964-4",
    "830114921-1",
    "900373913-4",
]

ESQUEMA = "muestreo_prueba"
# Dónde van las tablas temporales y cómo se llaman: (esquema, prefijo). En MariaDB
# extract lee solo la base conectada, así que van en scv con un prefijo.
UBICACION = {
    "postgres": (ESQUEMA, ""),
    "mariadb": ("scv", "muestreo_"),
    "mssql": (ESQUEMA, ""),
}


def _ejecutar(cursor, sentencias):
    for sql in sentencias:
        cursor.execute(sql)


def _filas():
    return ", ".join(
        f"({i}, '{t}', '{c}', '{n}')"
        for i, (t, c, n) in enumerate(zip(TARJETAS, CORREOS, NITS, strict=True))
    )


def _nombres(motor):
    esquema, prefijo = UBICACION[motor]
    return (
        f"{esquema}.{prefijo}tarjetas",
        f"{esquema}.{prefijo}secreta",
        f"{esquema}.{prefijo}lenta",
    )


def _tabla_tarjetas(nombre):
    return (
        f"CREATE TABLE {nombre} (id int, c1 varchar(30), correo varchar(100), "
        "nit varchar(20))"
    )


def _borrar_mssql(tarjetas, secreta):
    return [
        f"IF OBJECT_ID('{tarjetas}') IS NOT NULL DROP TABLE {tarjetas}",
        f"IF OBJECT_ID('{secreta}') IS NOT NULL DROP TABLE {secreta}",
        f"IF SCHEMA_ID('{ESQUEMA}') IS NOT NULL DROP SCHEMA {ESQUEMA}",
    ]


def _crear(motor, conn):
    tarjetas, secreta, lenta = _nombres(motor)
    cur = conn.cursor()
    if motor == "postgres":
        _ejecutar(
            cur,
            [
                f"DROP SCHEMA IF EXISTS {ESQUEMA} CASCADE",
                f"CREATE SCHEMA {ESQUEMA}",
                _tabla_tarjetas(tarjetas),
                f"INSERT INTO {tarjetas} VALUES {_filas()}",
                f"CREATE TABLE {secreta} (dato varchar(30))",
                f"CREATE VIEW {lenta} AS SELECT pg_sleep(3)::text AS espera",
                f"GRANT USAGE ON SCHEMA {ESQUEMA} TO lector",
                f"GRANT SELECT ON {tarjetas}, {lenta} TO lector",
            ],
        )
    elif motor == "mariadb":
        # El lector (scv) lee toda la base: aquí no hay tabla sin permiso
        _ejecutar(
            cur,
            [
                f"DROP VIEW IF EXISTS {lenta}",
                f"DROP TABLE IF EXISTS {tarjetas}, {secreta}",
                _tabla_tarjetas(tarjetas),
                f"INSERT INTO {tarjetas} VALUES {_filas()}",
                f"CREATE VIEW {lenta} AS SELECT SLEEP(3) AS espera",
                # Sin SHOW VIEW, extract falla entero (hallazgo aparte, previo al
                # muestreo); aquí se le da para probar el tiempo límite
                f"GRANT SHOW VIEW ON {lenta} TO 'scv'@'%'",
            ],
        )
    else:
        _ejecutar(
            cur,
            [
                *_borrar_mssql(tarjetas, secreta),
                f"EXEC('CREATE SCHEMA {ESQUEMA}')",
                _tabla_tarjetas(tarjetas),
                f"INSERT INTO {tarjetas} VALUES {_filas()}",
                f"CREATE TABLE {secreta} (dato varchar(30))",
                f"GRANT SELECT ON {tarjetas} TO lector",
                # Que la vea (VIEW DEFINITION) sin poder leerla (DENY SELECT): sin
                # permisos, SQL Server ni la muestra en el catálogo
                f"GRANT VIEW DEFINITION ON {secreta} TO lector",
                f"DENY SELECT ON {secreta} TO lector",
            ],
        )
    conn.commit()


def _borrar(motor, conn):
    tarjetas, secreta, lenta = _nombres(motor)
    cur = conn.cursor()
    if motor == "postgres":
        _ejecutar(cur, [f"DROP SCHEMA IF EXISTS {ESQUEMA} CASCADE"])
    elif motor == "mariadb":
        # MariaDB no borra los permisos de un objeto al borrarlo
        cur.execute("SHOW GRANTS FOR 'scv'@'%'")
        concedido = any("muestreo_lenta" in str(fila) for fila in cur.fetchall())
        if concedido:
            cur.execute(f"REVOKE SHOW VIEW ON {lenta} FROM 'scv'@'%'")
        _ejecutar(
            cur, [f"DROP VIEW IF EXISTS {lenta}", f"DROP TABLE IF EXISTS {tarjetas}"]
        )
    else:
        _ejecutar(cur, _borrar_mssql(tarjetas, secreta))
    conn.commit()


@pytest.fixture(params=["postgres", "mariadb", "mssql"])
def datos(request, lab_connect):
    motor = request.param
    admin = lab_connect(motor, "admin")
    _crear(motor, admin)
    try:
        yield motor
    finally:
        _borrar(motor, admin)


def test_muestreo_con_el_lector(datos, lab_env_file, tmp_path, caplog):
    motor = datos
    caplog.set_level(logging.DEBUG, logger="scavengr")
    config = EnvConfigManager(str(lab_env_file(motor, "lector"))).get_db_config()
    salida = tmp_path / "e.json"
    resultado = ExtractMetadata(
        config, sample=SampleOptions(rows=100, timeout=1)
    ).execute(str(salida))
    assert resultado.success, resultado.error_message
    texto = salida.read_text("utf-8")
    catalogo = json.loads(texto)

    tarjetas, secreta, lenta = _nombres(motor)
    tablas = {f"{t['schema']}.{t['name']}": t for t in catalogo["tables"]}
    columnas = {c["name"]: c["classification"] for c in tablas[tarjetas]["columns"]}
    assert (columnas["c1"]["level"], columnas["c1"]["category"]) == ("CRÍTICO", "pago")
    assert columnas["c1"]["evidence"]["pattern_matches"]["luhn"] == 6
    assert columnas["correo"]["evidence"]["pattern_matches"]["email"] == 6
    assert columnas["nit"]["evidence"]["pattern_matches"]["nit"] == 6

    avisos = {w["code"]: w for w in catalogo["warnings"]}
    muestreo = avisos["sample_incomplete"]
    if motor in ("postgres", "mssql"):
        assert secreta in muestreo["objects"]
        assert "sin permiso SELECT" in muestreo["message"]
    if motor in ("postgres", "mariadb"):
        assert lenta in muestreo["objects"]
        assert "tiempo agotado" in muestreo["message"]

    for valor in TARJETAS + CORREOS + NITS:
        assert valor not in texto, valor
        assert valor not in caplog.text, valor
        assert valor not in " ".join(resultado.warnings), valor
