"""Una sola plantilla de configuración: ``.env.example`` y lo que escribe ``init`` (PR
10e).

Antes eran dos textos distintos (el de ``init`` no traía ``DB_DRIVER`` ni el cifrado de
SQL Server). Ahora ``init`` escribe exactamente ``.env.example``, que documenta cada
variable que lee la configuración, y aparte, comentadas, las que la consola lee del
entorno y un ``.env`` no cambia. Las listas de variables salen del código: una variable
nueva sin documentar hace fallar la prueba.
"""

import re
from pathlib import Path

import pytest

from scavengr import cli
from scavengr.config.env_config import RETIRED_VARIABLES, EnvConfigManager
from scavengr.config.env_template import ENV_TEMPLATE

RAIZ = Path(__file__).resolve().parents[2]
PAQUETE = RAIZ / "scavengr"


def _variables_de_la_configuracion():
    """Las que lee EnvConfigManager: DB_* (con el prefijo por defecto) y las de
    salida."""
    codigo = (PAQUETE / "config" / "env_config.py").read_text(encoding="utf-8")
    db = {f"DB_{m}" for m in re.findall(r'f"\{prefix\}([A-Z_]+)"', codigo)}
    salida = set(re.findall(r'self\._get\("([A-Z_]+)"', codigo))
    # Las retiradas no se documentan (test_variables_retiradas.py)
    return (db | salida) - set(RETIRED_VARIABLES)


def _variables_del_entorno():
    """Las que el paquete lee directamente del proceso (os.environ / os.getenv)."""
    encontradas = set()
    for archivo in PAQUETE.rglob("*.py"):
        texto = archivo.read_text(encoding="utf-8")
        encontradas |= set(
            re.findall(
                r'(?:environ\.get|getenv)\(\s*"((?:SCAVENGR_|NO_|FORCE_)[A-Z_]*)"',
                texto,
            )
        )
    return encontradas


def test_env_example_es_la_plantilla():
    assert (RAIZ / ".env.example").read_bytes() == ENV_TEMPLATE.encode("utf-8")


def test_init_escribe_la_plantilla(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init"]) == 0
    assert (tmp_path / ".env").read_bytes() == ENV_TEMPLATE.encode("utf-8")


def test_documenta_cada_variable_de_la_configuracion():
    variables = _variables_de_la_configuracion()
    assert {"DB_TYPE", "DB_PASSWORD", "DB_ENCRYPT", "OUTPUT_FILE_PREFIX"} <= variables
    for variable in variables:
        assert re.search(rf"^(# )?{variable}=", ENV_TEMPLATE, re.M), variable


def test_las_del_entorno_van_aparte_y_comentadas():
    variables = _variables_del_entorno()
    assert {"SCAVENGR_CACHE_DIR", "SCAVENGR_NO_WELCOME", "NO_COLOR"} <= variables
    seccion = ENV_TEMPLATE.split("Estas NO van en un .env", 1)[1]
    for variable in variables:
        assert re.search(rf"^# {variable}\s{{2,}}\S", seccion, re.M), variable
        # Nunca como asignación: en un .env no tendrían efecto
        assert not re.search(rf"^{variable}=", ENV_TEMPLATE, re.M), variable


def test_es_un_env_valido(tmp_path):
    archivo = tmp_path / "prueba.env"
    archivo.write_text(ENV_TEMPLATE, encoding="utf-8")
    config = EnvConfigManager(str(archivo)).get_db_config()
    assert config["type"] == "postgresql" and config["port"] is None
    assert config["driver"] is None and config["encrypt"] is None


@pytest.mark.parametrize("caracter", ["\r", "\t"])
def test_texto_limpio(caracter):
    assert caracter not in ENV_TEMPLATE


def test_sin_emojis():
    assert all(ord(c) <= 0xFF for c in ENV_TEMPLATE)
