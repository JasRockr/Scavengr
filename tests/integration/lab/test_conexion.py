"""Conexión al laboratorio con la configuración que arma la CLI.

El laboratorio usa puertos no estándar (5433, 3307 y 14333) a propósito: si Scavengr
ignora `DB_PORT`, se conecta al puerto por defecto, donde no hay laboratorio o hay otra
base (hallazgo C1).
"""

import os
import subprocess
import sys

import pytest

from scavengr.config.env_config import EnvConfigManager
from scavengr.infrastructure.database import create_connector
from scavengr.infrastructure.source import create_engine_from_config

pytestmark = [
    pytest.mark.lab,
    # Los conectores de la 0.0.5 siguen publicados (obsoletos) hasta la 0.7
    pytest.mark.filterwarnings("ignore:.*se quitará en la 0.7:DeprecationWarning"),
]

ENGINES = ["postgres", "mariadb", "mssql"]

# Devuelve el nombre de la base y si existe una tabla que solo tiene el laboratorio
IDENTIDAD = {
    "postgres": "SELECT current_database(), to_regclass('ventas.items_hist') IS NOT "
    "NULL",
    "mariadb": (
        "SELECT DATABASE(), COUNT(*) > 0 FROM information_schema.tables "
        "WHERE table_schema = 'scv' AND table_name = 'items_hist'"
    ),
    "mssql": "SELECT DB_NAME(), CASE WHEN OBJECT_ID('ventas.items_hist') IS NULL THEN "
    "0 ELSE 1 END",
}


def _identidad(env_file, engine):
    config = EnvConfigManager(str(env_file)).get_db_config()
    connector = create_connector(config)
    connection = connector.connect()
    try:
        cursor = connection.cursor()
        cursor.execute(IDENTIDAD[engine])
        base, tiene_tabla = cursor.fetchone()
    finally:
        connector.close()
    return base, bool(tiene_tabla)


def _identidad_fuente(env_file, engine):
    """La misma consulta con el Engine de la fuente de SQLAlchemy (la de extract)."""
    config = EnvConfigManager(str(env_file)).get_db_config()
    sa_engine = create_engine_from_config(config)
    try:
        with sa_engine.connect() as connection:
            base, tiene_tabla = connection.exec_driver_sql(IDENTIDAD[engine]).one()
    finally:
        sa_engine.dispose()
    return base, bool(tiene_tabla)


@pytest.mark.parametrize("engine", ENGINES)
def test_la_fuente_respeta_db_port(lab_env_file, engine):
    """[C1] DB_PORT (y DB_DRIVER en SQL Server) llegan al Engine de la fuente."""
    assert _identidad_fuente(lab_env_file(engine), engine) == ("scv", True)


@pytest.mark.parametrize("engine", ["postgres", "mssql"])
def test_la_fuente_con_punto_y_coma_en_la_contrasena(lab_env_file, engine):
    """[A6][F2] El `;` de `Lect0r!;x=1` no corta la cadena: la URL va por partes."""
    assert _identidad_fuente(lab_env_file(engine, "lector"), engine) == ("scv", True)


@pytest.mark.parametrize("engine", ENGINES)
def test_respeta_db_port(lab_env_file, engine):
    """[C1] DB_PORT (y DB_DRIVER en SQL Server) llegan al driver."""
    assert _identidad(lab_env_file(engine), engine) == ("scv", True)


@pytest.mark.parametrize("engine", ["postgres", "mssql"])
def test_lector_password_con_punto_y_coma(lab_env_file, engine):
    """[A6] La contraseña de `lector` es `Lect0r!;x=1`: el `;` no debe cortar la cadena
    ODBC."""
    assert _identidad(lab_env_file(engine, "lector"), engine) == ("scv", True)


@pytest.mark.parametrize("engine", ENGINES)
def test_extract_cli_respeta_db_port(lab_env_file, tmp_path, engine):
    """[C1] `scavengr extract --env-file` llega al laboratorio de punta a punta."""
    env_file = lab_env_file(engine)
    salida = tmp_path / f"{engine}.dbml"
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("DB_")}
    entorno["PYTHONUTF8"] = "1"
    proceso = subprocess.run(
        [
            sys.executable,
            "-m",
            "scavengr",
            "extract",
            "--env-file",
            str(env_file),
            "-o",
            str(salida),
        ],
        cwd=tmp_path,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stdout + proceso.stderr
    assert "items_hist" in salida.read_text(encoding="utf-8")


@pytest.mark.parametrize("engine", ENGINES)
def test_extract_cli_env_file_exclusivo(lab_env_file, tmp_path, engine):
    """[A1] Con `--env-file` no cuentan el `.env` del directorio, el global ni el
    DB_HOST del proceso.

    Los tres apuntan a un host que no existe; si alguno pisara al `--env-file`, la
    extracción fallaría.
    """
    env_file = lab_env_file(engine)
    malo = "DB_HOST=no-existe.invalid\nDB_PORT=1\nDB_PASSWORD=mala\n"
    (tmp_path / ".env").write_text(malo, encoding="utf-8")
    (tmp_path / ".env.local").write_text(malo, encoding="utf-8")
    (tmp_path / ".scavengr.env").write_text(malo, encoding="utf-8")
    salida = tmp_path / f"{engine}.dbml"
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("DB_")}
    entorno.update(
        PYTHONUTF8="1",
        HOME=str(tmp_path),
        USERPROFILE=str(tmp_path),
        DB_HOST="no-existe.invalid",
    )
    proceso = subprocess.run(
        [
            sys.executable,
            "-m",
            "scavengr",
            "extract",
            "--env-file",
            str(env_file),
            "-o",
            str(salida),
        ],
        cwd=tmp_path,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stdout + proceso.stderr
    assert "items_hist" in salida.read_text(encoding="utf-8")
