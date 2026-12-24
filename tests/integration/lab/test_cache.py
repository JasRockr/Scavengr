"""[M3] La caché da el mismo DBML que la base y no mezcla usuarios.

- El DBML que sale de la caché (JSON) es idéntico al que sale de la base, en los tres
  motores, y su catálogo incrustado es el de la primera extracción.
- El admin y el usuario de solo lectura de la misma base tienen entradas distintas.
"""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.lab

ENGINES = ["postgres", "mariadb", "mssql"]


def _cli(*argv, cwd, cache_dir):
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("DB_")}
    entorno.update(
        PYTHONUTF8="1",
        SCAVENGR_CACHE_DIR=str(cache_dir),
        HOME=str(cwd),
        USERPROFILE=str(cwd),
    )
    entorno.pop("NO_COLOR", None)
    return subprocess.run(
        [sys.executable, "-m", "scavengr", *argv],
        cwd=cwd,
        env=entorno,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )


def _sin_fechas(dbml):
    """El DBML lleva la fecha de extracción y del escaneo; el resto debe ser igual. El
    catálogo incrustado al final también lleva la fecha: se compara aparte."""
    cuerpo = dbml.split("// scavengr-catalog v1 sha256=", 1)[0]
    return [
        linea
        for linea in cuerpo.splitlines()
        if "Fecha:" not in linea and "Escaneado por" not in linea
    ]


@pytest.mark.parametrize("engine", ENGINES)
def test_dbml_desde_la_cache_igual_que_desde_la_base(lab_env_file, tmp_path, engine):
    env_file = lab_env_file(engine)
    cache_dir = tmp_path / "cache"

    directo = _cli(
        "extract",
        "--env-file",
        str(env_file),
        "-o",
        "directo.dbml",
        cwd=tmp_path,
        cache_dir=cache_dir,
    )
    primera = _cli(
        "extract",
        "--env-file",
        str(env_file),
        "--cache",
        "-o",
        "primera.dbml",
        cwd=tmp_path,
        cache_dir=cache_dir,
    )
    segunda = _cli(
        "extract",
        "--env-file",
        str(env_file),
        "--cache",
        "-o",
        "segunda.dbml",
        cwd=tmp_path,
        cache_dir=cache_dir,
    )

    for proceso in (directo, primera, segunda):
        assert proceso.returncode == 0, proceso.stdout + proceso.stderr
    assert "desde la caché" not in primera.stdout
    assert "desde la caché" in segunda.stdout
    leer = lambda nombre: _sin_fechas((tmp_path / nombre).read_text(encoding="utf-8"))  # noqa: E731
    assert leer("primera.dbml") == leer("directo.dbml")
    assert leer("segunda.dbml") == leer("directo.dbml")
    assert not (tmp_path / ".scavengr_cache").exists()

    # El catálogo incrustado: la caché devuelve el mismo, con la fecha de la primera
    # extracción; el de la base solo difiere en la fecha
    from scavengr.infrastructure.parsers import read_dbml_file

    catalogo = lambda nombre: read_dbml_file(str(tmp_path / nombre))  # noqa: E731
    assert catalogo("segunda.dbml") == catalogo("primera.dbml")
    directo_ = catalogo("directo.dbml")
    assert (
        catalogo("primera.dbml").model_copy(
            update={"extracted_at": directo_.extracted_at}
        )
        == directo_
    )


def test_admin_y_lector_no_comparten_cache(lab_env_file, tmp_path):
    cache_dir = tmp_path / "cache"
    admin = _cli(
        "extract",
        "--env-file",
        str(lab_env_file("postgres", "admin")),
        "--cache",
        "-o",
        "a.dbml",
        cwd=tmp_path,
        cache_dir=cache_dir,
    )
    lector = _cli(
        "extract",
        "--env-file",
        str(lab_env_file("postgres", "lector")),
        "--cache",
        "-o",
        "l.dbml",
        cwd=tmp_path,
        cache_dir=cache_dir,
    )

    assert admin.returncode == lector.returncode == 0
    assert "desde la caché" not in lector.stdout
    assert len(list(cache_dir.glob("*.json"))) == 2

    info = _cli("cache", "info", cwd=tmp_path, cache_dir=cache_dir)
    assert "2 entradas" in info.stdout
    assert "(postgres)" in info.stdout and "(lector)" in info.stdout
