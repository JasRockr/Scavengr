"""El DBML que escribe ``extract`` contra el laboratorio, fijado archivo por archivo.

Los DBML dorados de ``tests/fixtures/dbml_lab/`` se grabaron con la extracción de la
0.0.5 (conectores y escáneres propios). Desde el PR 1c2, ``extract`` lee la base con
SQLAlchemy Inspector y escribe el DBML a partir del catálogo: por decisión del autor
(22 dic 2026) ese DBML es el mismo hasta que llegue pydbml (PR 1d). Si cambia, esta
prueba lo muestra; si el cambio es correcto, se regeneran con
``SCAVENGR_REGENERAR_DORADOS=1``. Desde el PR 1d2 termina con el catálogo incrustado.
"""

import os
import re
from pathlib import Path

import pytest

from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager

pytestmark = pytest.mark.lab

RAIZ = Path(__file__).resolve().parents[3]
DORADOS = RAIZ / "tests" / "fixtures" / "dbml_lab"
MOTOR = {"postgres": "postgresql", "mariadb": "mysql", "mssql": "mssql"}
CASOS = [(m, u) for m in ("postgres", "mariadb", "mssql") for u in ("lector", "admin")]
# Lo que cambia en cada ejecución: la fecha y los nombres que SQL Server genera con
# un sufijo aleatorio (UQ__clientes__AB6E6164B9DD6CAA) en cada instancia
FECHA = re.compile(r"\d{4}-\d{2}-\d{2}(T[\d:.]+)?")
NOMBRE_GENERADO = re.compile(r"\b(PK|FK|UQ|DF|CK)__\w+?__[0-9A-F]{8,16}\b")


# El catálogo incrustado al final (PR 1d2) lleva la fecha y la versión del servidor:
# el dorado fija la marca y la explicación, y no el hash ni los datos comprimidos
MARCA = "// scavengr-catalog v1 sha256="
DATOS = re.compile(r"^// [A-Za-z0-9+/=]+$")


def _estable(dbml: str, motor: str) -> str:
    lineas = []
    en_bloque = False
    for linea in dbml.splitlines():
        if linea.startswith(MARCA):
            en_bloque = True
            linea = MARCA + "<hash>"
        elif en_bloque and DATOS.match(linea):
            if lineas[-1] != "// <catálogo comprimido>":
                lineas.append("// <catálogo comprimido>")
            continue
        if linea.startswith("// Fecha:") or "Escaneado por Scavengr" in linea:
            linea = FECHA.sub("<fecha>", linea)
        lineas.append(linea)
    texto = "\n".join(lineas) + "\n"
    if motor == "mssql":
        texto = NOMBRE_GENERADO.sub("<generado por SQL Server>", texto)
    return texto


@pytest.mark.parametrize("motor, usuario", CASOS, ids=[f"{m}-{u}" for m, u in CASOS])
def test_dbml_del_laboratorio(lab_env_file, tmp_path, motor, usuario):
    manager = EnvConfigManager(str(lab_env_file(motor, usuario)))
    result = ExtractMetadata(
        manager.get_db_config(), manager.get_generation_config()
    ).execute(str(tmp_path / "e.dbml"))
    assert result.success, result.error_message
    dbml = _estable((tmp_path / "e.dbml").read_text(encoding="utf-8"), motor)

    dorado = DORADOS / f"{MOTOR[motor]}_{usuario}.dbml"
    if os.environ.get("SCAVENGR_REGENERAR_DORADOS") == "1":
        dorado.parent.mkdir(parents=True, exist_ok=True)
        dorado.write_text(dbml, encoding="utf-8", newline="\n")
    assert dbml == dorado.read_text(encoding="utf-8")
