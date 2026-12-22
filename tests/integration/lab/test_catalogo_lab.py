"""El catálogo ``scavengr.catalog/v1`` que produce ``extract`` contra el laboratorio.

Los catálogos dorados de ``tests/fixtures/catalog/`` son la salida real de cada motor
con cada usuario. Si una extracción cambia, esta prueba lo muestra: se revisa y, si el
cambio es correcto, se regeneran con ``SCAVENGR_REGENERAR_DORADOS=1``.
"""

import json
import os
import re
from pathlib import Path

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager

from .conftest import LAB

pytestmark = pytest.mark.lab

RAIZ = Path(__file__).resolve().parents[3]
DORADOS = RAIZ / "tests" / "fixtures" / "catalog"
ESQUEMA = RAIZ / "schemas" / "catalog" / "v1.json"
MOTOR = {"postgres": "postgresql", "mariadb": "mysql", "mssql": "mssql"}
CASOS = [(m, u) for m in ("postgres", "mariadb", "mssql") for u in ("lector", "admin")]
# SQL Server nombra las restricciones sin nombre explícito con un sufijo aleatorio
# (PK__clientes__3213E83F...): cambia en cada instancia, no es parte del esquema
NOMBRE_GENERADO = re.compile(r"^(PK|FK|UQ|DF|CK)__.+__[0-9A-F]{8,16}$")
GENERADO = "<generado por SQL Server>"
# Las imágenes del laboratorio tienen etiquetas flotantes (postgres:16, mariadb:10.11,
# 2022-latest): el dorado fija la versión mayor, no la de parche
VERSION_MAYOR = {"postgres": "16.", "mariadb": "10.11.", "mssql": "16."}


def _textos(valor):
    """Todos los textos (claves y valores) de un JSON."""
    if isinstance(valor, dict):
        for clave, item in valor.items():
            yield clave
            yield from _textos(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from _textos(item)
    elif isinstance(valor, str):
        yield valor


def _sin_nombres_generados(valor):
    """Cambia los nombres que genera SQL Server por un marcador; el resto, igual."""
    if isinstance(valor, dict):
        return {
            clave: (
                GENERADO
                if clave == "name"
                and isinstance(item, str)
                and NOMBRE_GENERADO.match(item)
                else _sin_nombres_generados(item)
            )
            for clave, item in valor.items()
        }
    if isinstance(valor, list):
        return [_sin_nombres_generados(item) for item in valor]
    return valor


def _estable(datos: dict, motor: str) -> dict:
    """Sin lo que cambia en cada ejecución: fecha, versión y nombres generados."""
    datos = dict(datos)
    datos["extracted_at"] = "2026-01-01T00:00:00Z"
    datos["generator"] = {"name": "scavengr", "version": "0.0.0"}
    if datos["source"].get("server_version"):
        datos["source"] = {
            **datos["source"],
            "server_version": "<versión del servidor>",
        }
    if motor == "mssql":
        datos = _sin_nombres_generados(datos)
    return datos


@pytest.mark.parametrize("motor, usuario", CASOS, ids=[f"{m}-{u}" for m, u in CASOS])
def test_catalogo_del_laboratorio(lab_env_file, tmp_path, motor, usuario):
    import jsonschema

    config = EnvConfigManager(str(lab_env_file(motor, usuario))).get_db_config()
    result = ExtractMetadata(config).execute(str(tmp_path / "e.dbml"))
    assert result.success, result.error_message
    texto = result.catalog.to_json()

    datos = json.loads(texto)
    contrasena = LAB[motor][usuario][1]
    valores = list(_textos(datos))
    assert contrasena not in valores, "la contraseña está en el catálogo"
    # Las del admin (x, root, postgres) son palabras que aparecen en el catálogo
    if len(contrasena) >= 10:
        assert not any(contrasena in v for v in valores), (
            "la contraseña está en el catálogo"
        )
    jsonschema.validate(datos, json.loads(ESQUEMA.read_text(encoding="utf-8")))
    assert datos["source"]["server_version"].startswith(VERSION_MAYOR[motor])

    dorado = DORADOS / f"{MOTOR[motor]}_{usuario}.json"
    if os.environ.get("SCAVENGR_REGENERAR_DORADOS") == "1":
        dorado.parent.mkdir(parents=True, exist_ok=True)
        dorado.write_text(
            json.dumps(_estable(datos, motor), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    assert _estable(datos, motor) == json.loads(dorado.read_text(encoding="utf-8"))
