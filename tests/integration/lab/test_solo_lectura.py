"""[N15] Scavengr no puede escribir en la base, aunque el usuario tenga permisos.

Dos barreras: ``execute_query`` solo envía consultas que empiezan por ``SELECT`` y nunca
confirma la transacción (PR 10f), y PostgreSQL y MySQL/MariaDB abren la sesión en modo
de solo lectura, así que una escritura falla aunque la haga el administrador. SQL Server
no tiene sesión de solo lectura; ahí la extracción avisa si el usuario puede escribir.

Las escrituras de prueba son `UPDATE … WHERE 1 = 0`: aunque pasaran, no cambian ningún
dato.
"""

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager
from scavengr.infrastructure.database import create_connector
from scavengr.utils.exceptions import ProcessingError

pytestmark = [
    pytest.mark.lab,
    # Los conectores de la 0.0.5 siguen publicados (obsoletos) hasta la 0.7; la
    # fuente nueva tiene sus propias pruebas en test_fuente_sqlalchemy_lab.py
    pytest.mark.filterwarnings("ignore:.*se quitará en la 0.7:DeprecationWarning"),
]

ESCRITURA = {
    "postgres": "UPDATE public.clientes SET id = id WHERE 1 = 0",
    "mariadb": "UPDATE clientes SET id = id WHERE 1 = 0",
}


def _config(env_file):
    return EnvConfigManager(str(env_file)).get_db_config()


@pytest.mark.parametrize("engine", list(ESCRITURA))
def test_la_sesion_rechaza_escribir_aunque_sea_el_admin(lab_env_file, engine):
    # Directo por el cursor del driver, sin pasar por execute_query: lo que se prueba
    # es la sesión que abre el conector (N15), no el filtro de execute_query
    connector = create_connector(_config(lab_env_file(engine, "admin")))
    connector.connect()
    try:
        cursor = connector.connection.cursor()
        with pytest.raises(Exception) as error:
            cursor.execute(ESCRITURA[engine])
    finally:
        connector.close()
    mensaje = str(error.value).lower()
    assert "read only" in mensaje or "read-only" in mensaje


@pytest.mark.parametrize("engine", list(ESCRITURA))
def test_execute_query_no_envia_una_escritura(lab_env_file, engine):
    # La primera barrera (PR 10f): execute_query rechaza lo que no es SELECT sin
    # llegar al motor
    connector = create_connector(_config(lab_env_file(engine, "admin")))
    connector.connect()
    try:
        with pytest.raises(ProcessingError, match="solo ejecuta consultas de lectura"):
            connector.execute_query(ESCRITURA[engine])
    finally:
        connector.close()


@pytest.mark.parametrize("engine", list(ESCRITURA))
def test_la_lectura_sigue_funcionando(lab_env_file, engine):
    connector = create_connector(_config(lab_env_file(engine, "admin")))
    connector.connect()
    try:
        assert connector.execute_query("SELECT 1") == [(1,)]
    finally:
        connector.close()


@pytest.mark.parametrize("engine", list(ESCRITURA))
def test_extraccion_en_sesion_de_solo_lectura(lab_env_file, tmp_path, engine):
    result = ExtractMetadata(_config(lab_env_file(engine, "admin"))).execute(
        str(tmp_path / "a.dbml")
    )

    assert result.success
    assert result.read_only_session is True
    assert result.security_warnings == []


def test_mssql_avisa_si_el_usuario_puede_escribir(lab_env_file, tmp_path):
    result = ExtractMetadata(_config(lab_env_file("mssql", "admin"))).execute(
        str(tmp_path / "a.dbml")
    )

    assert result.success
    assert result.read_only_session is False
    assert len(result.security_warnings) == 1
    assert "puede escribir" in result.security_warnings[0]
    assert "no modifica datos" in result.security_warnings[0]


def test_mssql_lector_no_recibe_ese_aviso(lab_env_file, tmp_path):
    result = ExtractMetadata(_config(lab_env_file("mssql", "lector"))).execute(
        str(tmp_path / "l.dbml")
    )

    assert result.success
    assert result.security_warnings == []
