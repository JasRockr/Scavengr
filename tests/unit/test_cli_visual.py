"""CLI con `rich` en una terminal interactiva; texto plano idéntico al de antes sin
ella.

Decisiones del autor (13 dic 2026): sin terminal (archivo, pipe, CI o `NO_COLOR`) la
salida no cambia, para no romper scripts ni los ejemplos de la documentación; en una
terminal interactiva, `rich` con el acento ámbar de la página de inicio.
"""

import io
import logging
import re
from unittest import mock

import pytest

from scavengr import cli

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
DBML = """Table ventas.pedidos {
  id int [pk]
  cliente_id int
}

Table ventas.items_hist {
  pedido_id int
}

Ref: ventas.pedidos.cliente_id > ventas.pedidos.id
"""


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    for var in ("NO_COLOR", "FORCE_COLOR", "SCAVENGR_FORCE_COLOR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("COLUMNS", "100")
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


@pytest.fixture
def interactiva(monkeypatch):
    """Simula una terminal interactiva en stdout y stderr."""
    monkeypatch.setattr(cli, "_interactive", lambda stream: True)


@pytest.fixture
def dbml(tmp_path):
    path = tmp_path / "esquema.dbml"
    path.write_text(DBML, encoding="utf-8")
    return path


def _cli(capsys, *argv):
    codigo = cli.main(list(argv))
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


def _plano(texto):
    return ANSI.sub("", texto)


class TestSinTerminal:
    def test_validate_igual_que_antes(self, capsys, dbml):
        codigo, out, err = _cli(capsys, "validate", "-i", str(dbml))
        assert codigo == 0
        assert (
            out
            == f"DBML válido: {dbml} (2 tablas, 1 relación)\n1 advertencia encontrada "
            "(1 tabla sin PK)\n"
        )
        assert err == "Aviso: Tabla 'ventas.items_hist' no tiene primary key definida\n"

    def test_ayuda_con_argparse_sin_rich(self):
        parser = cli.setup_argument_parser()
        assert parser.formatter_class is cli.ScavengrHelpFormatter

    def test_ayuda_en_espanol(self, capsys):
        with pytest.raises(SystemExit):
            cli.main(["validate", "--help"])
        ayuda = capsys.readouterr().out
        assert ayuda.startswith("Uso: scavengr validate")
        assert "opciones:" in ayuda and "Muestra esta ayuda y sale." in ayuda
        assert "usage" not in ayuda.lower() and "show this help" not in ayuda

    def test_interactiva_solo_con_terminal_y_color(self, monkeypatch):
        tty, pipe = mock.Mock(), mock.Mock()
        tty.isatty.return_value, pipe.isatty.return_value = True, False
        monkeypatch.setattr(cli, "supports_color", lambda stream: True)
        assert cli._interactive(tty) and not cli._interactive(pipe)
        monkeypatch.setattr(cli, "supports_color", lambda stream: False)
        assert not cli._interactive(tty)


class TestTerminalInteractiva:
    def test_validate_con_tabla_y_panel_de_avisos(self, capsys, dbml, interactiva):
        codigo, out, err = _cli(capsys, "validate", "-i", str(dbml))
        assert codigo == 0
        assert ANSI.search(out), "en una terminal, con color"
        texto_out, texto_err = _plano(out), _plano(err)
        assert "DBML válido" in texto_out
        assert re.search(r"Tablas\s+.*2", texto_out) and re.search(
            r"Relaciones\s+.*1", texto_out
        )
        assert "Avisos" in texto_err and "no tiene primary key definida" in texto_err
        assert "Aviso: " not in texto_err  # en un panel, no como línea suelta

    def test_error_de_sintaxis_muestra_el_fragmento(
        self, capsys, tmp_path, interactiva
    ):
        roto = tmp_path / "roto.dbml"
        roto.write_text(
            "Table ventas.pedidos {\n  id bigint [pk\n  estado varchar(20)\n}\n",
            encoding="utf-8",
        )
        codigo, _, err = _cli(capsys, "validate", "-i", str(roto))
        texto = _plano(err)
        assert codigo == 1
        assert "Errores" in texto and "Sintaxis DBML inválida" in texto
        assert "estado varchar(20)" in texto  # la línea del error
        assert re.search(r"^> 3 \| ", texto, re.M)  # con su número, marcada
        assert "^" in texto  # y la columna marcada

    def test_seguridad_en_panel(self, capsys, interactiva):
        consola = cli.Console(
            color_out=True, color_err=True, rich_out=True, rich_err=True
        )
        consola.security(["El usuario puede escribir en la base."])
        texto = _plano(capsys.readouterr().err)
        assert (
            "AVISO DE SEGURIDAD" in texto
            and "El usuario puede escribir en la base." in texto
        )
        assert "+=====" not in texto  # el recuadro ASCII es para la salida sin terminal

    def test_resumen_en_tabla(self, capsys):
        consola = cli.Console(
            color_out=True, color_err=True, rich_out=True, rich_err=True
        )
        consola.summary(
            "DBML generado: x.dbml (7 tablas)",
            "DBML generado: x.dbml",
            [("Tablas", "7"), ("Columnas", "33")],
        )
        texto = _plano(capsys.readouterr().out)
        assert "DBML generado: x.dbml" in texto and re.search(r"Columnas\s+.*33", texto)
        assert "(7 tablas)" not in texto

    def test_resumen_sin_terminal_es_la_linea_de_siempre(self, capsys):
        consola = cli.Console()
        consola.summary(
            "DBML generado: x.dbml (7 tablas)",
            "DBML generado: x.dbml",
            [("Tablas", "7")],
        )
        assert capsys.readouterr().out == "DBML generado: x.dbml (7 tablas)\n"

    def test_progreso_solo_en_terminal(self, capsys):
        with cli.Console().status("Leyendo columnas…") as paso:
            paso("Leyendo índices…")
        assert capsys.readouterr() == ("", "")

    def test_ayuda_con_rich_argparse(self, interactiva):
        from rich_argparse import RawDescriptionRichHelpFormatter

        parser = cli.setup_argument_parser()
        assert issubclass(parser.formatter_class, RawDescriptionRichHelpFormatter)
        assert "Scavengr" in _plano(parser.format_help())

    def test_consola_cp1252_usa_marcos_ascii(self, monkeypatch):
        crudo = io.BytesIO()
        flujo = io.TextIOWrapper(
            crudo, encoding="cp1252", errors="strict", write_through=True
        )
        monkeypatch.setattr("sys.stderr", flujo)
        consola = cli.Console(color_err=True, rich_err=True)
        consola.warnings(["Configuración con tildes: ñ y á."])
        flujo.flush()
        texto = crudo.getvalue().decode("cp1252")
        assert "tildes: ñ y á" in texto
        assert "╭" not in texto and "─" not in texto


def test_extract_informa_cada_paso(tmp_path):
    """La librería no escribe en la consola: avisa el paso a quien llama (la CLI)."""
    from scavengr.application import ExtractMetadata

    scanner = mock.MagicMock()
    scanner.get_columns.return_value = [
        ("public", "t", "id", "int", None, None, "NO", None)
    ]
    scanner.get_primary_keys.return_value = []
    scanner.get_foreign_keys.return_value = []
    scanner.get_indexes.return_value = []
    scanner.get_visibility_warnings.return_value = []
    scanner.get_security_warnings.return_value = []
    scanner.get_unextracted_objects.return_value = []
    pasos = []
    config = {
        "type": "postgresql",
        "host": "h",
        "name": "scv",
        "user": "u",
        "password": "p",
    }
    with (
        mock.patch("scavengr.application.extract.create_connector"),
        mock.patch("scavengr.application.extract.create_scanner", return_value=scanner),
    ):
        result = ExtractMetadata(config, progress=pasos.append).execute(
            str(tmp_path / "e.dbml")
        )
    assert result.success
    assert pasos[0].startswith("Conectando") and "Leyendo columnas…" in pasos
    assert pasos[-1] == "Escribiendo el DBML…"


def test_diccionario_cuenta_la_sensibilidad(tmp_path):
    from scavengr.application import GenerateDictionary

    path = tmp_path / "s.dbml"
    path.write_text(
        "Table s.t {\n  id int [pk]\n  email varchar(100)\n  religion varchar(20)\n}\n",
        encoding="utf-8",
    )
    result = GenerateDictionary().execute(str(path), str(tmp_path / "d.json"), "json")
    assert result.sensitivity_counts == {"CRÍTICO": 1, "ALTO": 1, "MEDIO": 0, "BAJO": 1}
