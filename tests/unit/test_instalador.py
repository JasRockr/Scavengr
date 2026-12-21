"""El instalador de la página: ``install/install.sh`` e ``install/install.ps1`` (PR
10e).

Muestran un plan antes de cambiar nada, no instalan una versión anterior a la que
corrige la auditoría y ofrecen las mismas opciones en los dos sistemas. Estas pruebas
ejecutan el modo de prueba (no cambia nada ni consulta la red); la instalación real se
prueba en el job ``installer`` del CI.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
SH = RAIZ / "install" / "install.sh"
PS1 = RAIZ / "install" / "install.ps1"
GUIA = RAIZ / "docs" / "guide" / "installation.md"

# Opción de install.sh -> parámetro de install.ps1
OPCIONES = {
    "--engines": "-Engines",
    "--yes": "-Yes",
    "--dry-run": "-DryRun",
    "--from": "-From",
    "--python": "-Python",
    "--remove-previous": "-RemovePrevious",
    "--no-modify-path": "-NoModifyPath",
    "--uninstall": "-Uninstall",
}

# install.ps1 es para Windows: fuera de Windows solo se prueba que lo diga
POWERSHELL = (
    (shutil.which("pwsh") or shutil.which("powershell")) if os.name == "nt" else None
)
PWSH_FUERA_DE_WINDOWS = shutil.which("pwsh") if os.name != "nt" else None
POSIX_SH = shutil.which("sh") if os.name != "nt" else None


def test_install_sh_es_posix_con_lf():
    datos = SH.read_bytes()
    assert datos.startswith(b"#!/bin/sh\n")
    assert b"\r\n" not in datos


def test_install_ps1_es_solo_ascii():
    # Windows PowerShell 5.1 puede leer mal un script UTF-8 descargado con irm
    texto = PS1.read_text(encoding="utf-8")
    assert all(ord(c) < 128 for c in texto), [c for c in texto if ord(c) >= 128][:5]


def test_install_ps1_nunca_cierra_la_sesion_de_quien_lo_ejecuta():
    # Con irm | iex, un exit cerraría la ventana de PowerShell: solo como archivo
    # (-File)
    lineas = [linea.strip() for linea in PS1.read_text(encoding="utf-8").splitlines()]
    # El exit de PowerShell (no el sys.exit del código Python que ejecuta)
    salidas = [
        linea
        for linea in lineas
        if re.search(r"(^|[;{]\s*)exit\b", linea) and not linea.startswith("#")
    ]
    assert salidas == ["if ($MyInvocation.MyCommand.Path) { exit $code }"]


def test_las_mismas_opciones_en_los_dos_y_en_la_guia():
    sh = SH.read_text(encoding="utf-8")
    ps1 = PS1.read_text(encoding="utf-8")
    guia = GUIA.read_text(encoding="utf-8")
    for opcion, parametro in OPCIONES.items():
        assert f"{opcion})" in sh, opcion
        assert re.search(rf"\[(string\[\]|string|switch)\]\${parametro[1:]}\b", ps1), (
            parametro
        )
        assert f"`{opcion}`" in guia and f"`{parametro}`" in guia, opcion


def test_la_misma_version_minima_en_los_dos():
    sh = re.search(r'^MIN_VERSION="([^"]+)"', SH.read_text(encoding="utf-8"), re.M)
    ps1 = re.search(r"\$MinVersion = '([^']+)'", PS1.read_text(encoding="utf-8"))
    assert sh and ps1 and sh.group(1) == ps1.group(1) == "0.0.5"


def test_el_sitio_publica_los_instaladores_con_su_huella():
    flujo = (RAIZ / ".github" / "workflows" / "docs.yml").read_text(encoding="utf-8")
    assert "install/install.sh" in flujo and "install/install.ps1" in flujo
    assert "sha256sum install.sh install.ps1 > SHA256SUMS" in flujo


# ------------------------------------------------------------ modo de prueba


def _pypi(tmp_path, version):
    archivo = tmp_path / "pypi.json"
    archivo.write_text(json.dumps({"info": {"version": version}}), encoding="utf-8")
    return archivo.as_uri()


def _entorno(**extra):
    entorno = {k: v for k, v in os.environ.items() if k != "SCAVENGR_PYPI_URL"}
    entorno.update(NO_COLOR="1", PYTHONIOENCODING="utf-8", **extra)
    return entorno


def _ps1(*args, **entorno):
    return subprocess.run(
        [
            POWERSHELL,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(PS1),
            *args,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_entorno(**entorno),
        stdin=subprocess.DEVNULL,
        timeout=120,
    )


def _sh(*args, **entorno):
    return subprocess.run(
        [POSIX_SH, str(SH), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_entorno(**entorno),
        stdin=subprocess.DEVNULL,
        timeout=120,
    )


def _ejecutores():
    casos = []
    if POWERSHELL:
        casos.append(pytest.param("ps1", id="install.ps1"))
    if POSIX_SH:
        casos.append(pytest.param("sh", id="install.sh"))
    return casos or [
        pytest.param(None, marks=pytest.mark.skip(reason="sin sh ni PowerShell"))
    ]


def _ejecutar(cual, sh_args, ps1_args, **entorno):
    return _sh(*sh_args, **entorno) if cual == "sh" else _ps1(*ps1_args, **entorno)


@pytest.mark.parametrize("cual", _ejecutores())
def test_modo_de_prueba_muestra_el_plan_y_no_cambia_nada(cual, tmp_path):
    r = _ejecutar(
        cual,
        [
            "--dry-run",
            "--yes",
            "--engines",
            "pg,mssql",
            "--from",
            str(RAIZ),
            "--python",
            sys.executable,
        ],
        [
            "-DryRun",
            "-Yes",
            "-Engines",
            "pg,mssql",
            "-From",
            str(RAIZ),
            "-Python",
            sys.executable,
        ],
    )
    assert r.returncode == 0, r.stderr
    assert "Plan" in r.stdout
    assert "scavengr[postgres,mssql] @ file:" in r.stdout
    assert "Drivers: PostgreSQL, SQL Server" in r.stdout
    assert "no se cambió nada" in r.stdout


@pytest.mark.parametrize("cual", _ejecutores())
def test_no_instala_una_version_anterior_a_la_minima(cual, tmp_path):
    url = _pypi(tmp_path, "0.0.4.post1")
    r = _ejecutar(
        cual,
        ["--yes", "--engines", "postgres", "--python", sys.executable],
        ["-Yes", "-Engines", "postgres", "-Python", sys.executable],
        SCAVENGR_PYPI_URL=url,
    )
    assert r.returncode == 1
    assert (
        "La versión publicada en PyPI es la 0.0.4.post1, anterior a la 0.0.5"
        in r.stderr
    )
    assert "Plan" not in r.stdout


@pytest.mark.parametrize("cual", _ejecutores())
def test_con_la_version_minima_publicada_sigue(cual, tmp_path):
    url = _pypi(tmp_path, "0.0.5")
    r = _ejecutar(
        cual,
        ["--dry-run", "--yes", "--engines", "none", "--python", sys.executable],
        ["-DryRun", "-Yes", "-Engines", "none", "-Python", sys.executable],
        SCAVENGR_PYPI_URL=url,
    )
    assert r.returncode == 0, r.stderr
    assert "0.0.5 (PyPI)" in r.stdout
    assert '"scavengr>=0.0.5"' in r.stdout
    assert "Sin drivers de base de datos" in r.stdout


@pytest.mark.parametrize("cual", _ejecutores())
def test_sin_terminal_y_sin_yes_no_adivina(cual):
    r = _ejecutar(
        cual,
        ["--from", str(RAIZ), "--python", sys.executable],
        ["-From", str(RAIZ), "-Python", sys.executable],
    )
    assert r.returncode == 1
    assert "Sin una terminal no puedo preguntar" in r.stderr


@pytest.mark.parametrize("cual", _ejecutores())
def test_motor_desconocido(cual):
    r = _ejecutar(
        cual,
        [
            "--dry-run",
            "--yes",
            "--engines",
            "oracle",
            "--from",
            str(RAIZ),
            "--python",
            sys.executable,
        ],
        [
            "-DryRun",
            "-Yes",
            "-Engines",
            "oracle",
            "-From",
            str(RAIZ),
            "-Python",
            sys.executable,
        ],
    )
    assert r.returncode == 1
    assert "Motor desconocido: oracle" in r.stderr


# ------------------------------------------------------------ desinstalar

# como nombra Scavengr cada entrada de caché
ENTRADA = "0123456789abcdef0123456789abcdef.json"


def _equipo(tmp_path):
    """Un equipo con restos de Scavengr: caché (con un archivo ajeno), la marca de la
    bienvenida y ~/.scavengr.env. Sin ningún scavengr en el PATH."""
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / ENTRADA).write_text("{}", encoding="utf-8")
    (cache / "notas.txt").write_text("de otra persona", encoding="utf-8")
    config = tmp_path / "config"
    config.mkdir()
    (config / "welcome").write_text("version: 0.0.5\n", encoding="utf-8")
    hogar = tmp_path / "hogar"
    hogar.mkdir()
    (hogar / ".scavengr.env").write_text("DB_PASSWORD=secreto\n", encoding="utf-8")
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    entorno = {
        "SCAVENGR_CACHE_DIR": str(cache),
        "SCAVENGR_CONFIG_DIR": str(config),
        "HOME": str(hogar),
        "USERPROFILE": str(hogar),
        # Solo lo del sistema: ningún scavengr, uv ni pipx de quien corre las pruebas
        "PATH": os.pathsep.join(
            [os.environ.get("SystemRoot", "C:\\Windows") + "\\System32"]
            if os.name == "nt"
            else ["/usr/bin", "/bin"]
        ),
    }
    return cache, config, hogar, trabajo, entorno


def _desinstalar(cual, trabajo, *extra, **entorno):
    sh_args = ["--uninstall", *extra]
    ps1_args = ["-Uninstall", *(OPCIONES.get(a, a) for a in extra)]
    cwd = os.getcwd()
    os.chdir(trabajo)
    try:
        return _ejecutar(cual, sh_args, ps1_args, **entorno)
    finally:
        os.chdir(cwd)


@pytest.mark.parametrize("cual", _ejecutores())
def test_desinstalar_en_modo_de_prueba_no_borra_nada(cual, tmp_path):
    cache, config, hogar, trabajo, entorno = _equipo(tmp_path)
    r = _desinstalar(cual, trabajo, "--dry-run", "--yes", **entorno)
    assert r.returncode == 0, r.stderr
    assert "1 entrada" in r.stdout and str(cache) in r.stdout
    assert str(config / "welcome") in r.stdout
    assert ".scavengr.env" in r.stdout and "no se tocan" in r.stdout.lower()
    assert "no se cambió nada" in r.stdout
    assert (cache / ENTRADA).exists() and (config / "welcome").exists()


@pytest.mark.parametrize("cual", _ejecutores())
def test_desinstalar_borra_solo_lo_de_scavengr(cual, tmp_path):
    cache, config, hogar, trabajo, entorno = _equipo(tmp_path)
    r = _desinstalar(cual, trabajo, "--yes", **entorno)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (cache / ENTRADA).exists()
    # Lo ajeno se queda, y con él la carpeta, y se dice
    assert (cache / "notas.txt").exists()
    assert "no está vacía" in r.stdout
    assert not config.exists()
    # Las credenciales nunca se borran solas
    assert (hogar / ".scavengr.env").exists()


@pytest.mark.parametrize("cual", _ejecutores())
def test_desinstalar_sin_restos(cual, tmp_path):
    _, _, _, trabajo, entorno = _equipo(tmp_path)
    entorno.update(
        SCAVENGR_CACHE_DIR=str(tmp_path / "no-existe"),
        SCAVENGR_CONFIG_DIR=str(tmp_path / "tampoco"),
        HOME=str(trabajo),
        USERPROFILE=str(trabajo),
    )
    r = _desinstalar(cual, trabajo, "--yes", **entorno)
    assert r.returncode == 0
    assert "No encontré nada de Scavengr" in r.stdout


@pytest.mark.parametrize("cual", _ejecutores())
def test_desinstalar_no_admite_opciones_de_instalacion(cual, tmp_path):
    r = _ejecutar(
        cual,
        ["--uninstall", "--engines", "postgres"],
        ["-Uninstall", "-Engines", "postgres"],
    )
    assert r.returncode == 1
    assert "no se combina con" in r.stderr


@pytest.mark.skipif(not PWSH_FUERA_DE_WINDOWS, reason="sin pwsh fuera de Windows")
def test_install_ps1_fuera_de_windows_remite_a_install_sh():
    # Los runners de Linux y macOS traen pwsh: el script de Windows no debe seguir ahí
    r = subprocess.run(
        [
            PWSH_FUERA_DE_WINDOWS,
            "-NoProfile",
            "-File",
            str(PS1),
            "-DryRun",
            "-Yes",
            "-Engines",
            "none",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_entorno(),
        stdin=subprocess.DEVNULL,
        timeout=120,
    )
    assert r.returncode == 1
    assert "install.ps1 es para Windows" in r.stderr and "install.sh" in r.stderr
    assert "Plan" not in r.stdout
