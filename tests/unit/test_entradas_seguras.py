"""Entradas no confiables: Scavengr no debe ser la puerta para atacar a quien lo usa.

Lo que Scavengr lee (DBML, el catálogo incrustado, ``.env``, la caché) y lo que copia
de la base o del DBML a sus salidas (Excel, CSV, consola) puede venir de alguien más.

- N34: un nombre o comentario que empieza con ``=`` llegaba vivo como fórmula al Excel
  del diccionario y del informe (openpyxl guarda así cualquier texto con ``=``), y el
  CSV no neutralizaba ``=``, ``+``, ``-``, ``@``, tabulador ni retorno.
- N35: los archivos se leían enteros, sin límite, y el bloque incrustado podía pedir
  hasta 256 MiB al descomprimirse aunque el DBML pesara unos KB.
- N38: un nombre con secuencias de escape (``ESC[2J``, OSC, retorno de carro o
  caracteres bidi) llegaba tal cual a la terminal.
- Caracteres de control que Excel no admite: antes rompían la exportación entera.
"""

import base64
import io
import logging
import tracemalloc
import zlib
from pathlib import Path

import pytest

from scavengr import cli
from scavengr.application.dictionary import GenerateDictionary
from scavengr.application.report import GenerateReport
from scavengr.application.validate import ValidateDBML
from scavengr.config import env_config
from scavengr.core import embedded_catalog
from scavengr.infrastructure.cache.metadata_cache import MetadataCache
from scavengr.infrastructure.parsers import DBMLParser, read_dbml, read_dbml_file
from scavengr.utils import exceptions as E
from scavengr.utils import input_limits

openpyxl = pytest.importorskip("openpyxl")

FORMULAS = """Table "=0"."=1+2" {
  id int
  "=SUM(1)" "=HYPERLINK(1)"
  telefono varchar(20)
}
"""


def _formulas(path: Path) -> list[str]:
    """Las celdas que Excel ejecutaría como fórmula."""
    libro = openpyxl.load_workbook(path)
    return [
        f"{hoja.title}!{celda.coordinate}"
        for hoja in libro
        for fila in hoja.iter_rows()
        for celda in fila
        if celda.data_type == "f"
    ]


def _textos(path: Path) -> set[str]:
    libro = openpyxl.load_workbook(path)
    return {
        celda.value
        for hoja in libro
        for fila in hoja.iter_rows()
        for celda in fila
        if isinstance(celda.value, str)
    }


@pytest.fixture
def dbml_formulas(tmp_path: Path) -> Path:
    path = tmp_path / "formulas.dbml"
    path.write_text(FORMULAS, encoding="utf-8")
    return path


# ------------------------------------------------------------------- N34: fórmulas


class TestFormulasEnExcel:
    def test_diccionario_sin_formulas(self, dbml_formulas, tmp_path):
        salida = tmp_path / "d.xlsx"
        r = GenerateDictionary().execute(str(dbml_formulas), str(salida), "excel")
        assert r.success, r.error_message
        assert _formulas(salida) == []
        # El texto se conserva tal cual: solo deja de ser fórmula
        assert {"=1+2", "=SUM(1)", "=HYPERLINK(1)"} <= _textos(salida)

    def test_diccionario_lo_avisa(self, dbml_formulas, tmp_path):
        salida = tmp_path / "d.xlsx"
        r = GenerateDictionary().execute(str(dbml_formulas), str(salida), "excel")
        avisos = [a for a in r.warnings if "fórmula" in a]
        assert len(avisos) == 1
        assert "TABLA" in avisos[0] and "NOMBRE_DATO" in avisos[0]

    def test_informe_sin_formulas(self, dbml_formulas, tmp_path):
        salida = tmp_path / "r.xlsx"
        r = GenerateReport(version="x").execute(str(dbml_formulas), str(salida))
        assert r.success, r.error_message
        assert _formulas(salida) == []
        assert "=HYPERLINK(1)" in _textos(salida)
        assert any("fórmula" in a for a in r.warnings)

    def test_sin_aviso_si_no_hay_nada_que_neutralizar(self, tmp_path):
        path = tmp_path / "limpio.dbml"
        path.write_text("Table t {\n  id int [pk]\n}\n", encoding="utf-8")
        salida = tmp_path / "d.xlsx"
        r = GenerateDictionary().execute(str(path), str(salida), "excel")
        assert r.success and not [a for a in r.warnings if "fórmula" in a]


class TestFormulasEnCSV:
    def _filas(self, path: Path) -> list[list[str]]:
        import csv

        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.reader(f))

    def test_apostrofo_delante(self, dbml_formulas, tmp_path):
        salida = tmp_path / "d.csv"
        r = GenerateDictionary().execute(str(dbml_formulas), str(salida), "csv")
        assert r.success, r.error_message
        celdas = [c for fila in self._filas(salida)[1:] for c in fila]
        assert "'=1+2" in celdas and "'=SUM(1)" in celdas
        assert not [c for c in celdas if c[:1] in ("=", "+", "-", "@", "\t", "\r")]

    def test_lo_avisa_con_las_columnas(self, dbml_formulas, tmp_path):
        salida = tmp_path / "d.csv"
        r = GenerateDictionary().execute(str(dbml_formulas), str(salida), "csv")
        avisos = [a for a in r.warnings if "apóstrofo" in a]
        assert len(avisos) == 1 and "TABLA" in avisos[0]

    def test_json_no_cambia(self, dbml_formulas, tmp_path):
        import json

        salida = tmp_path / "d.json"
        r = GenerateDictionary().execute(str(dbml_formulas), str(salida), "json")
        datos = json.loads(salida.read_text(encoding="utf-8"))
        assert any(e["TABLA"] == "=0.=1+2" for e in datos)
        assert not [a for a in r.warnings if "fórmula" in a or "apóstrofo" in a]


class TestCaracteresQueExcelNoAdmite:
    def test_no_rompe_la_exportacion_y_lo_avisa(self, tmp_path):
        path = tmp_path / "control.dbml"
        path.write_text('Table "a\x07b" {\n  id int\n}\n', encoding="utf-8")
        salida = tmp_path / "d.xlsx"
        r = GenerateDictionary().execute(str(path), str(salida), "excel")
        assert r.success, r.error_message
        # La tabla va con su esquema (public, como en DBML)
        assert any("a\\x07b" in texto for texto in _textos(salida))
        assert any("caracteres de control" in a for a in r.warnings)


# -------------------------------------------------------------- N35: tamaño máximo


@pytest.fixture
def limite_chico(monkeypatch):
    """Límites de unos bytes, para probar sin escribir archivos de decenas de MiB."""
    monkeypatch.setattr(input_limits, "MAX_DBML_BYTES", 64)
    monkeypatch.setattr(input_limits, "MAX_CATALOG_BYTES", 64)
    monkeypatch.setattr(input_limits, "MAX_ENV_BYTES", 64)


@pytest.fixture
def dbml_grande(tmp_path: Path) -> Path:
    path = tmp_path / "grande.dbml"
    path.write_text("Table t {\n" + "  c int\n" * 50 + "}\n", encoding="utf-8")
    return path


class TestLimitesDeTamano:
    def test_limites_por_defecto(self):
        assert input_limits.MAX_DBML_BYTES == 32 * 1024 * 1024
        assert input_limits.MAX_CATALOG_BYTES == 64 * 1024 * 1024
        assert input_limits.MAX_ENV_BYTES == 1024 * 1024

    def test_error_tipado_y_claro(self, dbml_grande):
        with pytest.raises(E.InputTooLarge) as err:
            read_dbml_file(str(dbml_grande), max_bytes=100)
        assert isinstance(err.value, E.ScavengrError)
        assert isinstance(err.value, ValueError)
        assert str(dbml_grande) in str(err.value)
        assert "límite" in str(err.value)

    def test_lee_como_mucho_el_limite(self, tmp_path, monkeypatch):
        """Un archivo que no termina nunca (``/dev/zero``, una tubería) no se lee
        entero: se piden ``max_bytes + 1`` bytes y nada más."""
        pedidos = []

        class Infinito(io.RawIOBase):
            def readable(self):
                return True

            def readinto(self, b):
                pedidos.append(len(b))
                b[:] = b"a" * len(b)
                return len(b)

        monkeypatch.setattr(
            input_limits, "_open", lambda path: io.BufferedReader(Infinito())
        )
        with pytest.raises(E.InputTooLarge):
            input_limits.read_bytes(str(tmp_path / "x"), max_bytes=1000, label="DBML")
        assert sum(pedidos) <= 1000 + 1 + io.DEFAULT_BUFFER_SIZE

    def test_read_dbml_file_usa_el_limite_global(self, dbml_grande, limite_chico):
        with pytest.raises(E.InputTooLarge):
            read_dbml_file(str(dbml_grande))

    def test_dbml_dice_como_cambiar_el_limite(self, dbml_grande, limite_chico):
        """Quien choca con el límite sabe cómo subirlo desde Python; la CLI no tiene
        opción para eso (decisión del autor, 24 dic 2026)."""
        with pytest.raises(E.InputTooLarge) as err:
            DBMLParser(str(dbml_grande)).parse()
        assert "read_dbml_file(ruta, max_bytes=...)" in str(err.value)

    def test_env_no_sugiere_read_dbml_file(self, tmp_path, limite_chico):
        path = tmp_path / ".env"
        path.write_text("DB_TYPE=postgresql\n" * 10, encoding="utf-8")
        with pytest.raises(E.ConfigError) as err:
            env_config._read_env_file(str(path))
        assert "read_dbml_file" not in str(err.value)

    def test_parser_propio(self, dbml_grande, limite_chico):
        with pytest.raises(E.InputTooLarge):
            DBMLParser(str(dbml_grande)).parse()

    def test_dictionary(self, dbml_grande, limite_chico, tmp_path):
        r = GenerateDictionary().execute(str(dbml_grande), str(tmp_path / "d.xlsx"))
        assert not r.success and "límite" in r.error_message
        assert "max_bytes" in r.error_message

    def test_report(self, dbml_grande, limite_chico, tmp_path):
        r = GenerateReport(version="x").execute(
            str(dbml_grande), str(tmp_path / "r.xlsx")
        )
        assert not r.success

    def test_validate(self, dbml_grande, limite_chico):
        r = ValidateDBML().execute(str(dbml_grande))
        assert not r.is_valid
        assert any("límite" in i.message for i in r.issues)

    def test_env(self, tmp_path, limite_chico):
        path = tmp_path / ".env"
        path.write_text("DB_TYPE=postgresql\n" * 10, encoding="utf-8")
        with pytest.raises(E.ConfigError, match="límite"):
            env_config._read_env_file(str(path))

    def test_env_dentro_del_limite_se_lee_igual(self, tmp_path):
        path = tmp_path / ".env"
        path.write_text("\ufeffDB_TYPE=postgresql\nDB_NAME=\n", encoding="utf-8")
        assert env_config._read_env_file(str(path)) == {
            "DB_TYPE": "postgresql",
            "DB_NAME": "",
        }

    def test_env_utf16_se_sigue_leyendo(self, tmp_path):
        path = tmp_path / ".env"
        path.write_text("DB_TYPE=mysql\n", encoding="utf-16")
        assert env_config._read_env_file(str(path)) == {"DB_TYPE": "mysql"}

    def test_cache_demasiado_grande_se_ignora_y_avisa(
        self, tmp_path, caplog, monkeypatch
    ):
        cache = MetadataCache(cache_dir=str(tmp_path))
        config = {"type": "postgresql", "host": "h", "database": "d", "user": "u"}
        assert cache.save(config, {"catalog": {"x": "y" * 500}})
        monkeypatch.setattr(input_limits, "MAX_CATALOG_BYTES", 64)
        with caplog.at_level(logging.WARNING, logger="scavengr"):
            assert cache.load(config) is None
        assert "límite" in caplog.text

    def test_cache_no_guarda_lo_que_no_podria_leer(self, tmp_path, caplog, monkeypatch):
        monkeypatch.setattr(input_limits, "MAX_CATALOG_BYTES", 64)
        cache = MetadataCache(cache_dir=str(tmp_path))
        config = {"type": "postgresql", "host": "h", "database": "d", "user": "u"}
        with caplog.at_level(logging.WARNING, logger="scavengr"):
            assert not cache.save(config, {"catalog": {"x": "y" * 500}})
        assert "límite" in caplog.text
        assert list(tmp_path.glob("*.json")) == []


# ------------------------------------------------- N35: bomba de descompresión real


def _bomba(cuerpo: str, descomprimido: int) -> str:
    """Un DBML con un bloque incrustado de pocos KB que se expande a
    ``descomprimido`` bytes; el hash es correcto, como lo haría un atacante."""
    import hashlib

    cuerpo = cuerpo.rstrip("\n") + "\n\n"
    datos = base64.b64encode(zlib.compress(b" " * descomprimido, 9)).decode()
    lineas = [datos[i : i + 76] for i in range(0, len(datos), 76)]
    hash_ = hashlib.sha256(cuerpo.encode("utf-8")).hexdigest()
    return (
        cuerpo
        + embedded_catalog.MARKER
        + hash_
        + "\n"
        + "".join(f"// {linea}\n" for linea in lineas)
    )


class TestBombaDeDescompresion:
    CUERPO = "Table t {\n  id int [pk]\n}\n"

    def test_limite_absoluto_por_defecto(self):
        assert embedded_catalog.MAX_BYTES == input_limits.MAX_CATALOG_BYTES

    def test_limite_proporcional_al_dbml(self):
        assert embedded_catalog.limit_for(1000) == 16 * 1000 + 1024 * 1024
        grande = 10 * input_limits.MAX_CATALOG_BYTES
        assert embedded_catalog.limit_for(grande) == embedded_catalog.MAX_BYTES

    def test_no_pasa_de_unos_mib_en_memoria(self):
        """50 MiB comprimidos en ~50 KB: la lectura no los pide (antes, hasta 256
        MiB)."""
        texto = _bomba(self.CUERPO, 50 * 1024 * 1024)
        assert len(texto) < 200_000
        tracemalloc.start()
        try:
            catalogo = read_dbml(texto)
            pico = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert pico < 16 * 1024 * 1024
        # Las tablas salen del DBML y se avisa que el bloque no se pudo leer
        assert [t.name for t in catalogo.tables] == ["t"]
        aviso = catalogo.warnings[0]
        assert aviso.code == "from_dbml" and "supera" in aviso.message

    def test_find_lo_dice(self):
        encontrado = embedded_catalog.find(_bomba(self.CUERPO, 4 * 1024 * 1024))
        assert encontrado is not None and encontrado.catalog is None
        assert "supera" in (encontrado.problem or "")


# ---------------------------------------------------- N38: caracteres de control


class TestConsola:
    PELIGROSOS = [
        ("\x1b[2J", "\\x1b[2J"),  # borra la pantalla
        ("\x1b]8;;http://x\x07clic\x1b]8;;\x07", "\\x1b]8;;http://x\\x07clic"),
        ("listo\rFALSO", "listo\\x0dFALSO"),  # retorno: reescribe la línea
        ("\u202enatsoc", "\\u202enatsoc"),  # bidi: invierte el texto
        ("\x9b31m", "\\x9b31m"),  # CSI de 8 bits
        ("a\x00b", "a\\x00b"),
    ]

    @pytest.mark.parametrize("texto, visible", PELIGROSOS)
    def test_texto_plano(self, texto, visible, capsys):
        consola = cli.Console()
        consola.info(f"tabla {texto}")
        consola.warning(f"tabla {texto}")
        salida = capsys.readouterr()
        for stream in (salida.out, salida.err):
            assert visible in stream
            assert texto not in stream

    @pytest.mark.parametrize("texto, visible", PELIGROSOS)
    def test_terminal_con_rich(self, texto, visible, capsys):
        consola = cli.Console(rich_out=True, rich_err=True)
        consola.info(f"tabla {texto}")
        consola.warnings([f"tabla {texto}"])
        consola.table([], ["Tabla"], [[f"tabla {texto}"]])
        salida = capsys.readouterr()
        for stream in (salida.out, salida.err):
            assert visible in stream
            assert texto not in stream

    def test_conserva_saltos_tabuladores_y_acentos(self, capsys):
        cli.Console().info("línea 1\n\tlínea 2 ñ 漢字")
        assert capsys.readouterr().out == "línea 1\n\tlínea 2 ñ 漢字\n"

    def test_los_colores_propios_siguen(self, capsys):
        cli.Console(color_out=True).success("listo")
        assert capsys.readouterr().out == f"{cli.Console.GREEN}listo\x1b[0m\n"

    def test_extracto_del_dbml(self, tmp_path, capsys):
        path = tmp_path / "x.dbml"
        path.write_text("Table t {\n  \x1b[2Jid int\n", encoding="utf-8")
        cli.Console(rich_err=True).dbml_excerpt(str(path), 2, 3)
        err = capsys.readouterr().err
        assert "\\x1b[2J" in err and "\x1b[2J" not in err
