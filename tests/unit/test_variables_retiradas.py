"""``SOURCE_SYSTEM_VERSION`` y ``SOURCE_ENVIRONMENT`` se retiran (PR 10e, decisión del
autor).

Se leían, pero ninguna salida las usó nunca: quien las definía esperaba un efecto que no
ocurría. Salen de la plantilla y de la documentación; si aparecen en la configuración,
``extract`` y ``dictionary`` avisan que no tienen efecto. En la librería,
``get_generation_config()`` sigue devolviendo sus claves por compatibilidad, con un
``DeprecationWarning`` si están definidas.
"""

import logging
import warnings
from pathlib import Path

import pytest

from scavengr import cli
from scavengr.config.env_config import RETIRED_VARIABLES, EnvConfigManager
from scavengr.config.env_template import ENV_TEMPLATE

RAIZ = Path(__file__).resolve().parents[2]
DBML = RAIZ / "tests" / "fixtures" / "dbml" / "validos" / "jerarquia.dbml"


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    for var in [
        k for k in __import__("os").environ if k.startswith(("DB_", "SOURCE_"))
    ]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def test_son_las_dos():
    assert RETIRED_VARIABLES == ("SOURCE_SYSTEM_VERSION", "SOURCE_ENVIRONMENT")


def test_no_estan_en_la_plantilla():
    for variable in RETIRED_VARIABLES:
        assert variable not in ENV_TEMPLATE


def test_sin_definir_no_hay_aviso():
    manager = EnvConfigManager()
    assert manager.retired_warnings() == []
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        config = manager.get_generation_config()
    # Las claves siguen, por compatibilidad
    assert config["source_system"]["version"] == "1.0"
    assert config["source_system"]["environment"] == "production"


def test_definidas_en_un_env_se_avisan(tmp_path):
    archivo = tmp_path / "x.env"
    archivo.write_text(
        "SOURCE_ENVIRONMENT=staging\nSOURCE_SYSTEM_NAME=ERP\n", encoding="utf-8"
    )
    manager = EnvConfigManager(str(archivo))
    avisos = manager.retired_warnings()
    assert len(avisos) == 1
    assert avisos[0].startswith("SOURCE_ENVIRONMENT no tiene efecto")
    with pytest.warns(DeprecationWarning, match="SOURCE_ENVIRONMENT"):
        config = manager.get_generation_config()
    assert config["source_system"]["environment"] == "staging"


def test_dictionary_lo_avisa(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("SOURCE_SYSTEM_VERSION", "2.1")
    codigo = cli.main(["dictionary", "-i", str(DBML), "-o", str(tmp_path / "d.json")])
    salida = capsys.readouterr()
    assert codigo == 0
    assert "Aviso: SOURCE_SYSTEM_VERSION no tiene efecto" in salida.err
