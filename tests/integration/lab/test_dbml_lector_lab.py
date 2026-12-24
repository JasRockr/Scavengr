"""El DBML de ``extract`` vuelve al mismo catálogo, contra el laboratorio (PR 1d2).

Decisión del autor (24 dic 2026): el DBML termina con el catálogo incrustado, así que
leerlo da exactamente lo que se extrajo. El bloque es el catálogo y nada más: sin la
contraseña, el usuario, el host ni el puerto.
"""

import base64
import zlib

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager
from scavengr.infrastructure.parsers import read_dbml_file

from .conftest import LAB

pytestmark = pytest.mark.lab

CASOS = [(m, u) for m in ("postgres", "mariadb", "mssql") for u in ("lector", "admin")]
MARCA = "// scavengr-catalog v1 sha256="


def _bloque(texto: str) -> str:
    lineas = texto.splitlines()
    marca = next(i for i, linea in enumerate(lineas) if linea.startswith(MARCA))
    datos = "".join(
        linea[3:]
        for linea in lineas[marca + 1 :]
        if linea.startswith("// ") and " " not in linea[3:]
    )
    return zlib.decompress(base64.b64decode(datos)).decode("utf-8")


@pytest.mark.parametrize("motor, usuario", CASOS, ids=[f"{m}-{u}" for m, u in CASOS])
def test_el_dbml_vuelve_al_mismo_catalogo(lab_env_file, tmp_path, motor, usuario):
    manager = EnvConfigManager(str(lab_env_file(motor, usuario)))
    ruta = tmp_path / "e.dbml"
    result = ExtractMetadata(
        manager.get_db_config(), manager.get_generation_config()
    ).execute(str(ruta))
    assert result.success, result.error_message

    assert read_dbml_file(str(ruta)) == result.catalog

    bloque = _bloque(ruta.read_text(encoding="utf-8"))
    contrasena = LAB[motor][usuario][1]
    if len(contrasena) >= 10:
        assert contrasena not in bloque, "la contraseña está en el bloque"
    # El usuario de MariaDB se llama como la base (scv): se buscan las claves
    for clave in ("host", "port", "user", "password"):
        assert f'"{clave}":' not in bloque, clave
