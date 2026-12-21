"""`scavengr info`: nombre, versión y diagnóstico del entorno (propuesto por el autor).

Sin terminal, una línea por dato (para scripts y para pegar en un reporte); en una
terminal interactiva, además, el nombre en ASCII art y una tabla. Nunca muestra el
contenido de la configuración: solo qué archivos se cargarían.
"""

import importlib
import logging
import re

import pytest

from scavengr import cli

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
BANNER = "/____/"


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    for var in ("NO_COLOR", "FORCE_COLOR", "SCAVENGR_FORCE_COLOR"):
        monkeypatch.delenv(var, raising=False)
    for var in [k for k in __import__("os").environ if k.startswith("DB_")]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("SCAVENGR_CACHE_DIR", str(tmp_path / "cache"))
    # PATH sin otras instalaciones: la prueba no depende de lo que haya en el equipo
    monkeypatch.setenv("PATH", str(tmp_path / "sin-scavengr"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def _info(capsys):
    codigo = cli.main(["info"])
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


def test_sin_terminal_una_linea_por_dato(capsys, tmp_path):
    codigo, out, err = _info(capsys)
    assert codigo == 0 and err == ""
    lineas = out.splitlines()
    assert lineas[0].startswith("Scavengr ")
    etiquetas = [linea.split(":", 1)[0] for linea in lineas[1:]]
    assert etiquetas == [
        "Python",
        "Entorno",
        "Paquete",
        "Dependencias",
        "Sistema",
        "PostgreSQL",
        "MySQL/MariaDB",
        "SQL Server",
        "Comando scavengr",
        "Configuración",
        "Caché",
        "Documentación",
        "Fuentes legales",
        "Repositorio",
        "Licencia",
    ]
    assert f"Caché: {tmp_path / 'cache'}" in out
    assert "Documentación: https://scavengr.jsonrivera.dev/docs/" in out
    assert BANNER not in out and not ANSI.search(out)


def test_en_terminal_con_el_nombre_y_una_tabla(capsys, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda stream: True)
    codigo, out, _ = _info(capsys)
    texto = ANSI.sub("", out)
    assert codigo == 0
    assert BANNER in texto and "Descubre lo que tus bases esconden" in texto
    assert re.search(r"PostgreSQL\s+.*psycopg2", texto)


def test_driver_que_falta_dice_como_instalarlo(capsys, monkeypatch):
    importar = importlib.import_module

    def sin_psycopg2(name, *args, **kwargs):
        if name.startswith("psycopg2"):
            raise ModuleNotFoundError("No module named 'psycopg2'", name="psycopg2")
        return importar(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", sin_psycopg2)
    _, out, _ = _info(capsys)
    assert 'PostgreSQL: no instalado (pip install "scavengr[postgres]")' in out


def test_driver_instalado_que_no_carga_no_se_da_por_ausente(capsys, monkeypatch):
    # pyodbc en un Linux sin unixODBC: el paquete está, pero su biblioteca del sistema
    # no. Python da ImportError con name='pyodbc' (visto en python:3.14-slim); decir
    # "no instalado" y sugerir reinstalarlo no lo arregla
    importar = importlib.import_module

    def sin_libodbc(name, *args, **kwargs):
        if name == "pyodbc":
            raise ImportError(
                "libodbc.so.2: cannot open shared object file: No such file or "
                "directory",
                name="pyodbc",
            )
        return importar(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", sin_libodbc)
    _, out, _ = _info(capsys)
    linea = next(linea for linea in out.splitlines() if linea.startswith("SQL Server:"))
    assert "instalado, pero no carga: libodbc.so.2" in linea
    assert "unixODBC" in linea
    assert "no instalado" not in linea


def test_motivo_de_varias_lineas_queda_en_una(capsys, monkeypatch):
    # En macOS, el error de dlopen ocupa varias líneas (visto en macos-latest): info
    # escribe una línea por dato, así que el motivo va en una sola
    importar = importlib.import_module

    def dlopen_macos(name, *args, **kwargs):
        if name == "pyodbc":
            raise ImportError(
                "dlopen(/x/pyodbc.so, 0x0002): Library not loaded: "
                "/opt/homebrew/lib/libodbc.2.dylib\n"
                "  Referenced from: /x/pyodbc.so\n  Reason: tried: "
                "'/opt/homebrew/lib/libodbc.2.dylib' (no such file)",
                name="pyodbc",
            )
        return importar(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", dlopen_macos)
    _, out, _ = _info(capsys)
    etiquetas = [linea.split(":", 1)[0] for linea in out.splitlines()[1:]]
    assert "  Referenced from" not in etiquetas and etiquetas[7] == "SQL Server"
    linea = next(linea for linea in out.splitlines() if linea.startswith("SQL Server:"))
    assert "Referenced from: /x/pyodbc.so Reason:" in linea


@pytest.mark.parametrize(
    "prefijo, orden",
    [
        # pipx y uv instalan cada herramienta en su propio entorno: pip install
        # instalaría el driver en otro Python. Se repiten los extras que ya están,
        # porque reinstalar con otros extras los quitaría
        (
            ".local/share/pipx/venvs/scavengr",
            'pipx install --force "scavengr[postgres,mssql]"',
        ),
        (
            "AppData/Roaming/uv/data/tools/scavengr",
            'uv tool install --force "scavengr[postgres,mssql]"',
        ),
        (
            ".local/share/uv/tools/scavengr",
            'uv tool install --force "scavengr[postgres,mssql]"',
        ),
        ("proyecto/.venv", 'pip install "scavengr[postgres]"'),
    ],
)
def test_driver_que_falta_con_la_orden_del_gestor(
    capsys, monkeypatch, tmp_path, prefijo, orden
):
    monkeypatch.setattr(cli.sys, "prefix", str(tmp_path / prefijo))
    monkeypatch.setattr(cli, "_installed_engines", lambda: ["SQL Server"])
    assert cli._add_driver_hint("postgres") == orden


def test_muestra_que_archivos_se_cargan_nunca_su_contenido(capsys, tmp_path):
    (tmp_path / ".env").write_text(
        "DB_TYPE=postgresql\nDB_PASSWORD=supersecreto123\n", encoding="utf-8"
    )
    _, out, _ = _info(capsys)
    assert "Configuración: " in out and ".env" in out
    assert "supersecreto123" not in out


def test_esta_en_la_ayuda(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    assert re.search(
        r"\{[^}]*\binfo\b[^}]*\}", capsys.readouterr().out
    )  # en la lista de comandos


# ---------------------------------------------------------------- instalaciones


def _instalacion(raiz, version, windows=True):
    """Una instalación falsa de Scavengr: su lanzador y su dist-info, como las deja
    pip."""
    scripts = raiz / ("Scripts" if windows else "bin")
    scripts.mkdir(parents=True)
    for nombre in ("scavengr", "scavengr.exe"):
        lanzador = scripts / nombre
        lanzador.write_text("", encoding="utf-8")
        lanzador.chmod(0o755)
    sitio = (
        raiz / "Lib" / "site-packages"
        if windows
        else raiz / "lib" / "python3.11" / "site-packages"
    )
    info = sitio / f"scavengr-{version}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: scavengr\nVersion: {version}\n", encoding="utf-8"
    )
    (raiz / "python.exe").write_text("", encoding="utf-8")
    return scripts


def test_avisa_otra_instalacion_en_el_path(capsys, monkeypatch, tmp_path):
    vieja = _instalacion(tmp_path / "Python312", "0.0.4.dev1")
    monkeypatch.setenv("PATH", str(vieja))
    codigo, out, err = _info(capsys)
    assert codigo == 0
    assert f"Comando scavengr: {vieja}" in out and "otra instalación" in out
    assert "0.0.4.dev1" in err
    assert f"{tmp_path / 'Python312' / 'python.exe'} -m pip uninstall scavengr" in err


def test_dice_si_la_otra_es_editable(capsys, monkeypatch, tmp_path):
    otra = _instalacion(tmp_path / "Python313", "0.0.5.dev104")
    info = next((tmp_path / "Python313").glob("Lib/site-packages/scavengr-*.dist-info"))
    repo = tmp_path / "repo"
    (info / "direct_url.json").write_text(
        '{"dir_info": {"editable": true}, "url": "' + repo.as_uri() + '"}',
        encoding="utf-8",
    )
    monkeypatch.setenv("PATH", str(otra))
    _, _, err = _info(capsys)
    assert f"versión 0.0.5.dev104, editable desde {repo}" in err


def test_sin_scavengr_en_el_path(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path / "vacio"))
    _, out, _ = _info(capsys)
    assert "Comando scavengr: no está en el PATH (usa python -m scavengr)" in out


def test_dice_si_corre_en_un_venv(capsys):
    import sys

    _, out, _ = _info(capsys)
    esperado = "venv" if sys.prefix != sys.base_prefix else "fuera de un venv"
    assert re.search(rf"^Entorno: {esperado}", out, re.M)
    assert re.search(r"^Paquete: .+scavengr", out, re.M)


def test_avisa_la_cache_de_versiones_anteriores(capsys, tmp_path):
    (tmp_path / ".scavengr_cache").mkdir()
    _, _, err = _info(capsys)
    assert ".scavengr_cache" in err and "scavengr cache clear" in err


# ---------------------------------------------------------------- dependencias


@pytest.fixture
def sin_rich_argparse(monkeypatch):
    import importlib.util

    original = importlib.util.find_spec

    def find_spec(name, *args, **kwargs):
        if name in ("rich_argparse", "dotenv"):
            return None
        return original(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)


def test_dependencias_completas(capsys):
    _, out, _ = _info(capsys)
    assert "Dependencias: completas" in out


def test_dice_que_dependencias_faltan(capsys, sin_rich_argparse):
    _, out, _ = _info(capsys)
    assert re.search(r"^Dependencias: faltan python-dotenv, rich-argparse", out, re.M)


def test_sin_rich_la_terminal_usa_la_salida_plana(sin_rich_argparse, monkeypatch):
    """Una instalación incompleta no termina en un traceback: la ayuda sale igual."""
    monkeypatch.setattr(cli, "supports_color", lambda stream: True)
    tty = __import__("unittest.mock").mock.Mock()
    tty.isatty.return_value = True
    assert cli._interactive(tty) is False
    assert cli.setup_argument_parser().formatter_class is cli.ScavengrHelpFormatter
