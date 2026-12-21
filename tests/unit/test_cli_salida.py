"""Salida de la CLI y efectos de la librería sobre la consola.

- N2: la CLI no rompe con `UnicodeEncodeError` en una consola cp1252.
- N29: con la salida redirigida en Windows, la CLI escribe en la página de la consola.
- M1: la librería no imprime ni configura el logging global.
- Salida de la CLI: cada mensaje una vez, sin fecha ni módulo salvo con `--verbose`,
  y con `NO_COLOR`/`FORCE_COLOR` respetados.
"""

import io
import logging
import os
import re
import subprocess
import sys

import pytest

from scavengr import cli

ANSI = re.compile(r"\x1b\[[0-9;]*m")
FECHA = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")

DBML = """Table ventas.pedidos {
  id int [pk]
  cliente_id int
}

Table ventas.items_hist {
  pedido_id int
}

Ref: ventas.pedidos.cliente_id > ventas.pedidos.id
"""


@pytest.fixture
def dbml(tmp_path):
    path = tmp_path / "esquema.dbml"
    path.write_text(DBML, encoding="utf-8")
    return path


@pytest.fixture
def sin_color(monkeypatch):
    for var in ("NO_COLOR", "FORCE_COLOR", "SCAVENGR_FORCE_COLOR"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture(autouse=True)
def logging_limpio():
    """La CLI añade un handler al logger `scavengr`; cada test empieza y termina sin
    él."""
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def _cli(capsys, *argv):
    codigo = cli.main(list(argv))
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


def _cp1252(*argv, cwd):
    """Ejecuta la CLI como en una consola Windows cp1252 (sin modo UTF-8)."""
    entorno = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONUTF8", "PYTHONIOENCODING")
    }
    entorno.update(PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
    return subprocess.run(
        [sys.executable, "-m", "scavengr", *argv],
        cwd=cwd,
        env=entorno,
        capture_output=True,
        timeout=60,
        check=False,
    )


class TestConsolaCp1252:
    """[N2] Ni la ayuda ni la salida de los comandos rompen en cp1252."""

    @pytest.mark.parametrize(
        "argv",
        [
            ["--help"],
            ["extract", "--help"],
            ["validate", "--help"],
            ["dictionary", "--help"],
            ["report", "--help"],
            ["init", "--help"],
        ],
    )
    def test_ayuda(self, tmp_path, argv):
        proceso = _cp1252(*argv, cwd=tmp_path)
        assert proceso.returncode == 0, proceso.stderr.decode("cp1252", "replace")
        assert b"UnicodeEncodeError" not in proceso.stderr

    def test_extract_con_error_de_configuracion(self, tmp_path):
        proceso = _cp1252(
            "extract", "--env-file", str(tmp_path / "no-existe.env"), cwd=tmp_path
        )
        assert proceso.returncode == 1
        assert b"UnicodeEncodeError" not in proceso.stderr
        assert b"no-existe.env" in proceso.stderr

    def test_validate_con_caracteres_fuera_de_cp1252(self, tmp_path):
        """Un nombre de archivo con caracteres que cp1252 no tiene no tumba la
        salida."""
        path = tmp_path / "esquema_数据.dbml"
        path.write_text(DBML, encoding="utf-8")
        proceso = _cp1252("validate", "-i", str(path), cwd=tmp_path)
        assert proceso.returncode == 0, proceso.stderr.decode("cp1252", "replace")
        assert b"UnicodeEncodeError" not in proceso.stderr + proceso.stdout


class _Terminal(io.BytesIO):
    def isatty(self):
        return True


def _flujo(crudo):
    """Un stdout/stderr como el de Python en Windows con la salida redirigida
    (cp1252)."""
    return io.TextIOWrapper(crudo, encoding="cp1252", write_through=True)


@pytest.fixture
def windows(monkeypatch):
    """Windows con una consola en cp850 (la OEM en español), sin pedir una codificación.

    Devuelve una función que pone un stdout y un stderr falsos y da sus bytes. Se llama
    dentro de la prueba: pytest reemplaza `sys.stdout`/`sys.stderr` entre el fixture y
    la prueba.
    """
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    monkeypatch.setattr(sys, "_xoptions", {})
    pagina(monkeypatch, 850)

    def instalar(err=None):
        crudo_out, crudo_err = io.BytesIO(), err if err is not None else io.BytesIO()
        out, err_ = _flujo(crudo_out), _flujo(crudo_err)
        for nombre, flujo in (("stdout", out), ("stderr", err_)):
            monkeypatch.setattr(f"sys.{nombre}", flujo)
            monkeypatch.setattr(f"sys.__{nombre}__", flujo)
        return crudo_out, crudo_err

    return instalar


def pagina(monkeypatch, codepage):
    monkeypatch.setattr(
        cli, "_console_output_codepage", lambda: codepage, raising=False
    )


class TestSalidaRedirigidaWindows:
    """[N29] Al redirigir la salida en Windows, PowerShell la lee con la página de la
    consola (cp850 en español); Python escribía en cp1252 y los acentos llegaban rotos:
    `scavengr ... 2> errores.txt` guardaba "configuraci¾n"."""

    def test_escribe_en_la_pagina_de_la_consola(self, windows):
        crudo_out, crudo_err = windows()
        cli._ensure_encodable_streams()
        print("versión", file=sys.stdout)
        print("configuración", file=sys.stderr)
        assert crudo_out.getvalue().rstrip() == "versión".encode("cp850")
        assert crudo_err.getvalue().rstrip() == "configuración".encode("cp850")

    def test_lo_que_la_consola_no_tiene_sale_como_interrogacion(self, windows):
        _, crudo_err = windows()
        cli._ensure_encodable_streams()
        print("esquema_数据 ✓", file=sys.stderr)
        assert crudo_err.getvalue().rstrip() == b"esquema_?? ?"

    def test_consola_utf8(self, windows, monkeypatch):
        pagina(monkeypatch, 65001)
        _, crudo_err = windows()
        cli._ensure_encodable_streams()
        print("configuración ✓", file=sys.stderr)
        assert crudo_err.getvalue().rstrip() == "configuración ✓".encode()

    def test_terminal_interactiva_no_cambia(self, windows):
        windows(err=_Terminal())
        cli._ensure_encodable_streams()
        assert sys.stderr.encoding == "cp1252"
        assert sys.stdout.encoding == "cp850"

    @pytest.mark.parametrize(
        "pedido",
        [
            {"env": ("PYTHONIOENCODING", "cp1252")},
            {"env": ("PYTHONUTF8", "1")},
            {"xoptions": {"utf8": True}},
        ],
        ids=["PYTHONIOENCODING", "PYTHONUTF8", "-X utf8"],
    )
    def test_codificacion_pedida_se_respeta(self, windows, monkeypatch, pedido):
        if "env" in pedido:
            monkeypatch.setenv(*pedido["env"])
        else:
            monkeypatch.setattr(sys, "_xoptions", pedido["xoptions"])
        windows()
        cli._ensure_encodable_streams()
        assert sys.stdout.encoding == "cp1252"
        assert sys.stderr.encoding == "cp1252"

    def test_no_toca_la_salida_que_captura_quien_llama(self, windows, monkeypatch):
        """Quien llama a `main()` con su propio stdout (pytest, un programa que captura
        la
        salida) lo lee en su codificación: solo cambian los flujos del proceso."""
        windows()
        propio = _flujo(io.BytesIO())
        monkeypatch.setattr("sys.stderr", propio)
        cli._ensure_encodable_streams()
        assert sys.stderr.encoding == "cp1252"
        assert sys.stdout.encoding == "cp850"

    @pytest.mark.parametrize("codepage", [0, 99999])
    def test_sin_consola_o_pagina_desconocida_no_cambia(
        self, windows, monkeypatch, codepage
    ):
        """Un proceso sin consola (un servicio, una tarea programada) no tiene página
        que
        imitar, y una página que Python no conoce tampoco: se queda la de Python."""
        pagina(monkeypatch, codepage)
        windows()
        cli._ensure_encodable_streams()
        assert sys.stderr.encoding == "cp1252"

    @pytest.mark.skipif(sys.platform == "win32", reason="fuera de Windows")
    def test_fuera_de_windows_no_hay_pagina_de_consola(self):
        assert cli._console_output_codepage() == 0


class TestLibreriaSinEfectos:
    """[M1] La librería no escribe en la consola ni configura el logging global."""

    def test_importar_y_cargar_configuracion_no_imprime(self, tmp_path):
        codigo = (
            "import scavengr\n"
            "from scavengr.config.env_config import EnvConfigManager\n"
            "EnvConfigManager()\n"
        )
        entorno = {k: v for k, v in os.environ.items() if not k.startswith("DB_")}
        entorno.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path))
        proceso = subprocess.run(
            [sys.executable, "-c", codigo],
            cwd=tmp_path,
            env=entorno,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert proceso.returncode == 0, proceso.stderr
        assert (proceso.stdout, proceso.stderr) == ("", "")

    def test_paquete_con_null_handler(self):
        handlers = logging.getLogger("scavengr").handlers
        assert any(isinstance(h, logging.NullHandler) for h in handlers)

    def test_setup_logging_no_toca_el_root_ni_stdout(self):
        from scavengr.utils import setup_logging

        root = logging.getLogger()
        antes = (list(root.handlers), root.level, sys.stdout)
        setup_logging(verbose=True)
        assert (list(root.handlers), root.level, sys.stdout) == antes

    def test_provide_user_feedback_obsoleto(self, capsys):
        from scavengr.utils import provide_user_feedback

        with pytest.warns(DeprecationWarning):
            provide_user_feedback("hola", "info")
        capsys.readouterr()


class TestSalidaDeLaCli:
    def test_validate_cada_mensaje_una_vez(self, capsys, dbml, sin_color):
        codigo, out, err = _cli(capsys, "validate", "-i", str(dbml))
        texto = out + err

        assert codigo == 0
        assert texto.count("no tiene primary key") == 1
        assert len(re.findall(r"2 tablas", texto)) == 1

    def test_sin_fecha_ni_modulo_por_defecto(self, capsys, dbml, sin_color):
        _, out, err = _cli(capsys, "validate", "-i", str(dbml))

        assert not FECHA.search(out + err)
        assert "scavengr.application" not in out + err
        assert "[INFO]" not in out + err and "[SUCCESS]" not in out + err

    def test_verbose_muestra_fecha_y_modulo(self, capsys, dbml, sin_color):
        _, out, err = _cli(capsys, "--verbose", "validate", "-i", str(dbml))

        assert FECHA.search(err)
        assert "scavengr.application.validate" in err

    def test_errores_y_avisos_van_a_stderr(self, capsys, tmp_path, sin_color):
        codigo, out, err = _cli(
            capsys, "validate", "-i", str(tmp_path / "no-existe.dbml")
        )

        assert codigo == 1
        assert "no-existe.dbml" in err
        assert "no-existe.dbml" not in out

    def test_sin_tty_no_hay_color(self, capsys, dbml, sin_color):
        _, out, err = _cli(capsys, "validate", "-i", str(dbml))
        assert not ANSI.search(out + err)

    def test_force_color(self, capsys, dbml, sin_color, monkeypatch):
        monkeypatch.setenv("FORCE_COLOR", "1")
        _, out, err = _cli(capsys, "validate", "-i", str(dbml))
        assert ANSI.search(out + err)

    def test_no_color_gana_a_force_color(self, capsys, dbml, sin_color, monkeypatch):
        monkeypatch.setenv("FORCE_COLOR", "1")
        monkeypatch.setenv("NO_COLOR", "1")
        _, out, err = _cli(capsys, "validate", "-i", str(dbml))
        assert not ANSI.search(out + err)

    def test_extract_dice_que_archivo_cargo(
        self, capsys, tmp_path, sin_color, monkeypatch
    ):
        """[A1] La CLI muestra el archivo de configuración aunque luego no pueda
        conectar."""
        for key in [k for k in os.environ if k.startswith("DB_")]:
            monkeypatch.delenv(key)
        env_file = tmp_path / "x.env"
        env_file.write_text(
            "DB_TYPE=postgresql\nDB_HOST=127.0.0.1\nDB_PORT=1\nDB_NAME=a\nDB_USER=b\nDB_PASSWORD=c\n",
            encoding="utf-8",
        )
        monkeypatch.chdir(tmp_path)
        codigo, out, err = _cli(
            capsys,
            "extract",
            "--env-file",
            str(env_file),
            "-o",
            str(tmp_path / "o.dbml"),
        )

        assert codigo == 1
        assert (out + err).count(str(env_file)) == 1

    def test_extract_sin_archivos_dice_variables_del_proceso(
        self, capsys, tmp_path, sin_color, monkeypatch
    ):
        """[A1] Sin .env, la CLI lo dice como información, no como aviso."""
        for key in [k for k in os.environ if k.startswith("DB_")]:
            monkeypatch.delenv(key)
        for key, value in dict(
            DB_TYPE="postgresql",
            DB_HOST="127.0.0.1",
            DB_PORT="1",
            DB_NAME="a",
            DB_USER="b",
            DB_PASSWORD="c",
        ).items():
            monkeypatch.setenv(key, value)
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("USERPROFILE", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        _, out, err = _cli(capsys, "extract", "-o", str(tmp_path / "o.dbml"))

        assert "Configuración: variables del proceso (no hay archivos .env)" in out
        assert "Aviso" not in err
