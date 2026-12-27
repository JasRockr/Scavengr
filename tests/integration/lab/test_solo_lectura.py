"""[N15] Scavengr no puede escribir en la base, aunque el usuario tenga permisos.

Dos barreras: ``execute_query`` solo envía consultas que empiezan por ``SELECT`` (PR
10f), y PostgreSQL y MySQL/MariaDB abren la sesión en modo de solo lectura, así que una
escritura falla aunque la haga el administrador. Desde la 0.5.0 las dos son de la fuente
de SQLAlchemy (los conectores de la 0.0.5 se quitaron). SQL Server
no tiene sesión de solo lectura; ahí la extracción avisa si el usuario puede escribir.

Las escrituras de prueba son `UPDATE … WHERE 1 = 0`: aunque pasaran, no cambian ningún
dato.
"""

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager
from scavengr.infrastructure.source import create_engine_from_config
from scavengr.infrastructure.source.native import ConnectionQueries
from scavengr.utils.exceptions import ProcessingError

pytestmark = pytest.mark.lab

ESCRITURA = {
    "postgres": "UPDATE public.clientes SET id = id WHERE 1 = 0",
    "mariadb": "UPDATE clientes SET id = id WHERE 1 = 0",
}


def _config(env_file):
    return EnvConfigManager(str(env_file)).get_db_config()


@pytest.mark.parametrize("engine", list(ESCRITURA))
def test_execute_query_no_envia_una_escritura(lab_env_file, engine):
    # La primera barrera (PR 10f): execute_query rechaza lo que no es SELECT sin
    # llegar al motor; la sesión de solo lectura se prueba en
    # test_fuente_sqlalchemy_lab.py
    sa_engine = create_engine_from_config(_config(lab_env_file(engine, "admin")))
    try:
        with sa_engine.connect() as conexion:
            consultas = ConnectionQueries(conexion)
            with pytest.raises(
                ProcessingError, match="solo ejecuta consultas de lectura"
            ):
                consultas.execute_query(ESCRITURA[engine])
            assert consultas.execute_query("SELECT 1") == [(1,)]
    finally:
        sa_engine.dispose()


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
