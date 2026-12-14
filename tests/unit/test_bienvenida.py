"""Bienvenida en el primer uso (PR 10e, decisión del autor).

La primera vez que se usa la CLI en una terminal interactiva, antes del comando, sale
un panel con el nombre, la versión, tres pasos para empezar y qué hace Scavengr con la
base (solo lee la estructura). Después sigue el comando como siempre. Se recuerda con
una marca en la carpeta de configuración del usuario que solo guarda la versión y la
fecha. Nunca sale sin terminal (scripts, CI) ni con ``SCAVENGR_NO_WELCOME=1``.
"""

import logging
import re
import sys
from pathlib import Path

import pytest

from scavengr import cli

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
TITULO = "Para empezar"


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    for var in (
        "NO_COLOR",
        "FORCE_COLOR",
        "SCAVENGR_FORCE_COLOR",
        "SCAVENGR_NO_WELCOME",
    ):
        monkeypatch.delenv(var, raising=False)
    for var in [k for k in __import__("os").environ if k.startswith("DB_")]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("SCAVENGR_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("SCAVENGR_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("PATH", str(tmp_path / "sin-scavengr"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda stream: True)


def _ejecutar(capsys, argv=("info",)):
    codigo = cli.main(list(argv))
    salida = capsys.readouterr()
    return codigo, ANSI.sub("", salida.out), _plano(ANSI.sub("", salida.err))


def _plano(texto: str) -> str:
    """El texto del panel sin el marco ni los saltos de línea del ajuste al ancho."""
    return " ".join(re.sub(r"[\u2500-\u257f|+]", " ", texto).split())


def _marca(tmp_path) -> Path:
    return tmp_path / "config" / "welcome"


def test_primera_vez_en_terminal_da_la_bienvenida_y_sigue_con_el_comando(
    capsys, terminal, tmp_path
):
    codigo, out, err = _ejecutar(capsys)
    assert codigo == 0
    assert TITULO in err and cli._TAGLINE in err
    for paso in ("scavengr init", "scavengr extract -o esquema.dbml", "scavengr info"):
        assert paso in err
    # Lo que hace con la base, sin prometer de más
    assert "Solo lee la estructura de la base" in err
    assert "nunca el contenido de las tablas" in err
    assert "SCAVENGR_NO_WELCOME=1" in err
    # La bienvenida va a stderr: la salida del comando no cambia
    assert TITULO not in out and "Python" in out
    assert _marca(tmp_path).is_file()


def test_la_segunda_vez_no_sale(capsys, terminal):
    _ejecutar(capsys)
    _, _, err = _ejecutar(capsys)
    assert TITULO not in err


def test_la_marca_solo_guarda_la_version_y_la_fecha(capsys, terminal, tmp_path):
    _ejecutar(capsys)
    lineas = _marca(tmp_path).read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 2
    assert lineas[0] == f"version: {cli.__version__}"
    assert re.fullmatch(r"fecha: \d{4}-\d{2}-\d{2}", lineas[1])


def test_sin_terminal_no_sale_ni_se_marca(capsys, tmp_path):
    codigo, _, err = _ejecutar(capsys)
    assert codigo == 0 and err == ""
    assert not _marca(tmp_path).exists()


@pytest.mark.parametrize("valor", ["1", "true", "si"])
def test_la_variable_la_omite(capsys, terminal, monkeypatch, tmp_path, valor):
    monkeypatch.setenv("SCAVENGR_NO_WELCOME", valor)
    _, _, err = _ejecutar(capsys)
    assert TITULO not in err
    assert not _marca(tmp_path).exists()


def test_la_variable_en_cero_no_la_omite(capsys, terminal, monkeypatch):
    monkeypatch.setenv("SCAVENGR_NO_WELCOME", "0")
    _, _, err = _ejecutar(capsys)
    assert TITULO in err


def test_scavengr_sin_comando_tambien_la_muestra(capsys, terminal, tmp_path):
    codigo, out, err = _ejecutar(capsys, argv=())
    assert codigo == 1  # sin comando, la ayuda y código 1, como siempre
    assert TITULO in err and "Uso:" in out
    assert _marca(tmp_path).is_file()


def test_si_no_puede_guardar_la_marca_lo_dice(capsys, terminal, monkeypatch, tmp_path):
    # Un archivo donde debería ir la carpeta: no se puede crear la marca
    bloqueo = tmp_path / "bloqueo"
    bloqueo.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SCAVENGR_CONFIG_DIR", str(bloqueo / "config"))
    codigo, _, err = _ejecutar(capsys)
    assert codigo == 0
    assert TITULO in err
    assert "No se pudo guardar que ya la viste" in err


def test_sin_drivers_remite_a_info(capsys, terminal, monkeypatch):
    monkeypatch.setattr(cli, "_installed_engines", lambda: [])
    _, _, err = _ejecutar(capsys)
    assert "No hay ningún driver de base de datos instalado" in err


def test_con_drivers_dice_cuales(capsys, terminal, monkeypatch):
    monkeypatch.setattr(cli, "_installed_engines", lambda: ["PostgreSQL", "SQL Server"])
    _, _, err = _ejecutar(capsys)
    assert "Drivers instalados: PostgreSQL, SQL Server" in err


@pytest.mark.parametrize(
    "plataforma, variables, esperado",
    [
        ("win32", {"APPDATA": "{tmp}/roaming"}, "{tmp}/roaming/Scavengr"),
        ("darwin", {}, "{tmp}/Library/Application Support/Scavengr"),
        ("linux", {"XDG_CONFIG_HOME": "{tmp}/xdg"}, "{tmp}/xdg/scavengr"),
        ("linux", {}, "{tmp}/.config/scavengr"),
    ],
)
def test_carpeta_de_configuracion_por_sistema(
    monkeypatch, tmp_path, plataforma, variables, esperado
):
    monkeypatch.delenv("SCAVENGR_CONFIG_DIR")
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(var, raising=False)
    for var, valor in variables.items():
        monkeypatch.setenv(var, valor.format(tmp=tmp_path))
    monkeypatch.setattr(sys, "platform", plataforma)
    assert cli.default_config_dir() == Path(esperado.format(tmp=tmp_path))
