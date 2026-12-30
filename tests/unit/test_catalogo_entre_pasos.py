"""[A5][D5] El catálogo viaja entre pasos: el DBML deja de ser formato intermedio.

- ``dictionary`` y ``report`` leen el catálogo (del bloque incrustado del DBML, del
  DBML con pydbml o de un JSON ``scavengr.catalog/v2``) y no el parser propio.
- ``extract -o x.json`` escribe el catálogo; ``dictionary``, ``report`` y
  ``validate`` aceptan ``-i x.json`` (D5, sin flags nuevos: el formato sale de la
  extensión).
- Con los catálogos del laboratorio, el diccionario y el informe son los mismos que
  con el parser propio sobre sus DBML: los servicios ven el tipo y el valor por
  defecto tal como los escribe el DBML.
- ``dictionary`` y ``report`` repiten los avisos del catálogo que afectan su salida
  (decisión del autor, 26 dic 2026): no la nota de origen de un DBML externo ni los
  objetos no extraídos, que ya avisa ``extract``.
"""

import json
import logging
from pathlib import Path
from unittest import mock

import pytest

from scavengr import cli
from scavengr.application import (
    ExtractMetadata,
    GenerateDictionary,
    GenerateReport,
    ValidateDBML,
)
from scavengr.application.catalog_input import load_catalog, output_warnings
from scavengr.application.classification import classify_catalog
from scavengr.catalog import CatalogWarning, parse_catalog, read_catalog_file
from scavengr.core.catalog_entities import (
    display_default,
    display_type,
    to_database_schema,
)
from scavengr.core.entities import DatabaseSchema
from scavengr.core.services import StatisticsAnalyzerService
from scavengr.infrastructure.formatters import DBMLFormatter
from scavengr.infrastructure.parsers import DBMLParser
from scavengr.utils import exceptions as E
from scavengr.utils import input_limits
from tests.unit.fuente_falsa import catalogo, col, fk, fuente, indice, tabla

RAIZ = Path(__file__).resolve().parents[2]
CASOS = sorted(p.stem for p in (RAIZ / "tests/fixtures/catalog").glob("*.json"))


def _catalogo_dorado(caso: str):
    texto = (RAIZ / "tests/fixtures/catalog" / f"{caso}.json").read_text("utf-8")
    return parse_catalog(texto)


def _esquema_viejo(caso: str) -> DatabaseSchema:
    """Lo que leían ``dictionary`` y ``report`` hasta el 1e: el parser propio sobre
    el DBML dorado (grabado de la misma base que el catálogo dorado)."""
    leido = DBMLParser(str(RAIZ / "tests/fixtures/dbml_lab" / f"{caso}.dbml")).parse()
    return DatabaseSchema(
        name="Database", tables=leido["tables"], relationships=leido["relationships"]
    )


@pytest.fixture
def cat_lab():
    return catalogo(
        tabla(
            "public",
            "clientes",
            [
                col("id", nullable=False, default="nextval('c_id_seq'::regclass)"),
                col("email", "character varying(255)", comment="Correo de contacto"),
                col("alta", "timestamp without time zone", default="now()"),
                col("saldo", "numeric(12,2)", default="((0))"),
                col("nota", "text", default="NULL"),
            ],
            pk=["id"],
            indices=[indice("idx_email", [("expr", "lower(email)")])],
        ),
        tabla(
            "ventas",
            "items",
            [col("pedido_id", nullable=False), col("linea", nullable=False)],
            pk=["pedido_id", "linea"],
            fks=[fk(["pedido_id"], "public", "clientes", ["id"], "fk_items")],
        ),
        tabla("public", "v_clientes", [col("id")], kind="view"),
    )


# ---------------------------------------------------------- del catálogo al dominio


class TestEsquemaDesdeElCatalogo:
    def test_tipo_como_lo_escribe_el_dbml(self):
        assert display_type("character varying(100)") == "varchar(100)"
        assert display_type("timestamp without time zone") == "timestamp"
        assert display_type("int unsigned") == "int unsigned"  # sin comillas
        assert display_type("integer") == "integer"

    def test_valor_por_defecto_como_lo_escribe_el_dbml(self):
        assert display_default("((0))") == "(0)"
        assert display_default("NULL") is None
        assert display_default("  now()\n") == "now()"
        assert display_default(None) is None
        # Lo que DBML no puede escribir (una comilla invertida) llega igual
        assert display_default("`x`") == "`x`"

    def test_tablas_columnas_y_relaciones(self, cat_lab):
        esquema = to_database_schema(cat_lab)
        clientes, items, vista = esquema.tables
        assert clientes.name == "public.clientes" and clientes.schema == "public"
        assert [c.name for c in clientes.columns] == [
            "id",
            "email",
            "alta",
            "saldo",
            "nota",
        ]
        id_, email, alta, saldo, nota = clientes.columns
        assert id_.is_pk and not id_.is_nullable
        assert email.type == "varchar(255)" and email.note == "Correo de contacto"
        assert alta.type == "timestamp" and alta.default == "now()"
        # El default va con el texto del motor (1i): solo el DBML lo limpia
        assert saldo.default == "((0))" and nota.default == "NULL"
        assert [c.is_pk for c in items.columns] == [True, True]  # PK compuesta
        (rel,) = esquema.relationships
        assert (rel.from_table, rel.columns, rel.to_table, rel.ref_columns) == (
            "ventas.items",
            ["pedido_id"],
            "public.clientes",
            ["id"],
        )
        assert rel.constraint_name == "fk_items"
        assert clientes.is_master and not items.is_master
        assert vista.is_view
        (ix,) = clientes.indexes
        assert ix.columns == ["lower(email)"] and ix.expressions == [True]

    def test_particion_y_comentario_en_la_nota(self):
        cat = catalogo(
            tabla("public", "e", [col("id")], kind="partitioned_table", comment="Ev"),
            tabla("public", "e_2026", [col("id")], partition_of="public.e"),
        )
        padre, hija = to_database_schema(cat).tables
        assert padre.note == "Tabla particionada\nEv"
        assert hija.note == "Partición de public.e"

    @pytest.mark.parametrize("caso", CASOS)
    def test_diccionario_igual_al_del_parser_propio(self, caso):
        """Los mismos campos que con el parser propio. OBSERVACIONES conserva cada
        observación y suma los índices y el comentario de la tabla (1i); el default
        va con el texto del motor."""
        viejo = GenerateDictionary()._generate_dictionary_entries(_esquema_viejo(caso))
        nuevo = GenerateDictionary()._generate_dictionary_entries(
            to_database_schema(_catalogo_dorado(caso))
        )
        assert len(nuevo) == len(viejo)
        for antes, ahora in zip(viejo, nuevo, strict=True):
            campos = [c for c in antes if c != "OBSERVACIONES"]
            assert {c: ahora[c] for c in campos} == {c: antes[c] for c in campos}
            partes = set(ahora["OBSERVACIONES"].split(" | "))
            for parte in antes["OBSERVACIONES"].split(" | "):
                if parte == "Sin observaciones especiales":
                    continue
                if parte.startswith("🔧 Default: "):
                    assert any(p.startswith("🔧 Default: ") for p in partes)
                else:
                    assert parte in partes, (ahora["NOMBRE_DATO"], parte)

    @pytest.mark.parametrize("caso", CASOS)
    def test_informe_igual_al_del_parser_propio(self, caso):
        """Igual, más la sección ``estructura`` (1i)."""
        viejo = StatisticsAnalyzerService().analyze_schema(_esquema_viejo(caso))
        nuevo = StatisticsAnalyzerService().analyze_schema(
            to_database_schema(_catalogo_dorado(caso))
        )
        nuevo.pop("estructura")
        viejo.pop("estructura")
        assert nuevo == viejo


def test_tablas_mas_conectadas_empates_por_nombre():
    """El orden de un empate no depende del orden en que llegan las relaciones."""
    cat = catalogo(
        tabla("s", "b", [col("id")], pk=["id"]),
        tabla("s", "a", [col("id")], pk=["id"]),
        tabla(
            "s",
            "c",
            [col("b_id"), col("a_id")],
            fks=[
                fk(["b_id"], "s", "b", ["id"]),
                fk(["a_id"], "s", "a", ["id"]),
            ],
        ),
    )
    tablas = StatisticsAnalyzerService().analyze_schema(to_database_schema(cat))[
        "analisis_relaciones"
    ]["tablas_mas_conectadas"]
    assert [t["tabla"] for t in tablas] == ["s.c", "s.a", "s.b"]


# --------------------------------------------------------------- leer el catálogo


@pytest.fixture
def json_lab(tmp_path, cat_lab):
    path = tmp_path / "esquema.json"
    path.write_text(cat_lab.model_dump_json(by_alias=True, indent=2), "utf-8")
    return path


@pytest.fixture
def dbml_lab(tmp_path, cat_lab):
    path = tmp_path / "esquema.dbml"
    path.write_text(DBMLFormatter(cat_lab, project_name="p").format(), "utf-8")
    return path


class TestLeerCatalogo:
    def test_json(self, json_lab, cat_lab):
        assert read_catalog_file(str(json_lab)) == cat_lab
        assert load_catalog(str(json_lab)) == cat_lab

    def test_dbml_con_el_catalogo_incrustado(self, dbml_lab, cat_lab):
        assert load_catalog(str(dbml_lab)) == cat_lab

    def test_extension_sin_distinguir_mayusculas(self, json_lab, tmp_path, cat_lab):
        mayus = tmp_path / "ESQUEMA.JSON"
        mayus.write_bytes(json_lab.read_bytes())
        assert load_catalog(str(mayus)) == cat_lab

    def test_json_que_no_existe(self, tmp_path):
        with pytest.raises(E.FileNotFoundError, match="Catálogo no encontrado"):
            read_catalog_file(str(tmp_path / "no.json"))

    def test_json_invalido(self, tmp_path):
        path = tmp_path / "x.json"
        path.write_text('{"tables": []}', "utf-8")
        with pytest.raises(E.InvalidCatalog):
            read_catalog_file(str(path))

    def test_json_demasiado_grande(self, json_lab, monkeypatch):
        monkeypatch.setattr(input_limits, "MAX_CATALOG_BYTES", 64)
        with pytest.raises(E.InputTooLarge, match="límite"):
            read_catalog_file(str(json_lab))

    def test_json_con_limite_propio(self, json_lab):
        with pytest.raises(E.InputTooLarge):
            read_catalog_file(str(json_lab), max_bytes=10)


def test_aviso_de_defaults_ocultos_no_habla_del_dbml():
    """El catálogo ahora también sale en JSON y llega al diccionario: el aviso no
    puede decir "El DBML sale sin esos default"."""
    from scavengr.infrastructure.database.scanners import MSSQLScanner

    escaner = MSSQLScanner.__new__(MSSQLScanner)
    with mock.patch.object(
        MSSQLScanner, "_execute_query", return_value=[("dbo", "t", "c")]
    ):
        (aviso,) = escaner._hidden_defaults_warnings()
    assert "DBML" not in aviso.message
    assert aviso.message.endswith("Esos default no se extraen.")


class TestAvisosQueAfectanLaSalida:
    def test_visibilidad_si(self):
        cat = catalogo(
            tabla("dbo", "t", [col("id")]),
            avisos=[
                CatalogWarning(
                    code="hidden_defaults",
                    message="No se ven los valores por defecto de 1 columna",
                    objects=["dbo.t.id"],
                )
            ],
        )
        assert "No se ven los valores por defecto de 1 columna" in output_warnings(cat)

    def test_no_extraidos_no(self):
        cat = catalogo(
            tabla("public", "t", [col("id")], pk=["id"]),
            no_extraidos=[("function", "public.f")],
        )
        assert any(w.code == "unextracted" for w in cat.warnings)
        assert output_warnings(cat) == []

    def test_dbml_externo_sin_la_nota_de_origen(self, tmp_path):
        path = tmp_path / "externo.dbml"
        path.write_text(
            "Enum estado {\n  a\n  b\n}\n\nTable t {\n  id int [pk]\n  e estado\n}\n",
            "utf-8",
        )
        cat = load_catalog(str(path))
        avisos = output_warnings(cat)
        assert len([w for w in cat.warnings if w.code == "from_dbml"]) == 2
        assert len(avisos) == 1 and "1 enum" in avisos[0]

    def test_dbml_editado_si(self, dbml_lab):
        texto = dbml_lab.read_text("utf-8").replace("Table", "Table", 1)
        texto = texto.replace("  email varchar(255)", "  correo varchar(255)", 1)
        dbml_lab.write_text(texto, "utf-8")
        avisos = output_warnings(load_catalog(str(dbml_lab)))
        assert any(a.startswith("El DBML cambió") for a in avisos)

    def test_bloque_danado_si(self, dbml_lab):
        texto = dbml_lab.read_text("utf-8")
        lineas = texto.rstrip("\n").split("\n")
        lineas[-1] = "// !!!!"
        dbml_lab.write_text("\n".join(lineas) + "\n", "utf-8")
        avisos = output_warnings(load_catalog(str(dbml_lab)))
        assert any(
            a.startswith("El catálogo incrustado no se pudo leer") for a in avisos
        )


# ------------------------------------------------------------- dictionary y report


class TestDiccionarioDesdeElCatalogo:
    def test_json_igual_que_dbml(self, json_lab, dbml_lab, tmp_path):
        filas = []
        for entrada in (json_lab, dbml_lab):
            salida = tmp_path / f"{entrada.suffix[1:]}.json"
            r = GenerateDictionary().execute(str(entrada), str(salida), "json")
            assert r.success, r.error_message
            filas.append(json.loads(salida.read_text("utf-8")))
        assert filas[0] == filas[1]
        assert len(filas[0]) == 8

    def test_recibe_el_catalogo_directo(self, cat_lab, tmp_path):
        salida = tmp_path / "d.json"
        r = GenerateDictionary().execute(cat_lab, str(salida), "json")
        assert r.success and r.entries_count == 8

    def test_no_usa_el_parser_propio(self, dbml_lab, tmp_path):
        with mock.patch.object(DBMLParser, "parse", side_effect=AssertionError):
            r = GenerateDictionary().execute(
                str(dbml_lab), str(tmp_path / "d.json"), "json"
            )
        assert r.success, r.error_message

    def test_repite_los_avisos_que_afectan(self, tmp_path):
        cat = catalogo(
            tabla("dbo", "t", [col("id")], pk=["id"]),
            avisos=[CatalogWarning(code="hidden_defaults", message="Ocultos")],
        )
        r = GenerateDictionary().execute(cat, str(tmp_path / "d.json"), "json")
        assert "Ocultos" in r.warnings

    def test_dbml_invalido_dice_linea_y_columna(self, tmp_path):
        path = tmp_path / "malo.dbml"
        path.write_text("Table t {\n  id int [pk\n}\n", "utf-8")
        r = GenerateDictionary().execute(str(path), str(tmp_path / "d.json"), "json")
        assert not r.success
        assert "línea" in r.error_message and "scavengr validate" in r.error_message

    def test_json_que_no_existe(self, tmp_path):
        r = GenerateDictionary().execute(
            str(tmp_path / "no.json"), str(tmp_path / "d.json"), "json"
        )
        assert not r.success and "Catálogo no encontrado" in r.error_message


class TestInformeDesdeElCatalogo:
    def test_json_igual_que_dbml(self, json_lab, dbml_lab, tmp_path):
        analisis = []
        for entrada in (json_lab, dbml_lab):
            salida = tmp_path / f"{entrada.suffix[1:]}.json"
            r = GenerateReport(version="x").execute(str(entrada), str(salida))
            assert r.success, r.error_message
            analisis.append(json.loads(salida.read_text("utf-8"))["analisis"])
        assert analisis[0] == analisis[1]

    def test_recibe_el_catalogo_directo(self, cat_lab, tmp_path):
        r = GenerateReport(version="x").execute(cat_lab, str(tmp_path / "r.json"))
        assert r.success and r.tables_analyzed == 3

    def test_no_usa_el_parser_propio(self, dbml_lab, tmp_path):
        with mock.patch.object(DBMLParser, "parse", side_effect=AssertionError):
            r = GenerateReport(version="x").execute(
                str(dbml_lab), str(tmp_path / "r.json")
            )
        assert r.success, r.error_message

    def test_dice_por_que_no_pudo_leer(self, tmp_path):
        path = tmp_path / "malo.json"
        path.write_text("{", "utf-8")
        r = GenerateReport(version="x").execute(str(path), str(tmp_path / "r.json"))
        assert not r.success and "scavengr.catalog/v2" in r.error_message


# ----------------------------------------------------------------------- validate


class TestValidateCatalogo:
    def test_valido_con_recuentos(self, json_lab):
        r = ValidateDBML().execute(str(json_lab))
        assert r.is_valid
        assert (r.tables_count, r.relationships_count) == (3, 1)

    def test_avisa_tabla_sin_pk_como_con_un_dbml(self, json_lab, dbml_lab):
        for entrada in (json_lab, dbml_lab):
            avisos = [
                w.message for w in ValidateDBML().execute(str(entrada)).get_warnings()
            ]
            assert not any("v_clientes" in a for a in avisos)  # una vista no
        cat = catalogo(tabla("public", "t", [col("id")]))
        json_lab.write_text(cat.model_dump_json(by_alias=True), "utf-8")
        avisos = [
            w.message for w in ValidateDBML().execute(str(json_lab)).get_warnings()
        ]
        assert any("public.t" in a and "primary key" in a for a in avisos)

    def test_contrato_roto(self, tmp_path):
        path = tmp_path / "x.json"
        path.write_text('{"schema_version": "scavengr.catalog/v1"}', "utf-8")
        r = ValidateDBML().execute(str(path))
        assert not r.is_valid
        # Un v1 incompleto se lee como v2 y falla por lo que le falta
        assert any("scavengr.catalog/v2" in e.message for e in r.get_errors())

    def test_demasiado_grande(self, json_lab, monkeypatch):
        monkeypatch.setattr(input_limits, "MAX_CATALOG_BYTES", 64)
        r = ValidateDBML().execute(str(json_lab))
        assert not r.is_valid and any("límite" in e.message for e in r.get_errors())


# ------------------------------------------------------------------------ extract


class TestExtractJSON:
    def test_escribe_el_catalogo(self, tmp_path, cat_lab):
        salida = tmp_path / "esquema.json"
        with fuente(cat_lab):
            r = ExtractMetadata({"type": "postgresql", "host": "h"}).execute(
                str(salida)
            )
        assert r.success, r.error_message
        # extract le suma la clasificación de cada columna (D4)
        assert read_catalog_file(str(salida)) == r.catalog == classify_catalog(cat_lab)
        assert (r.tables_count, r.columns_count, r.relationships_count) == (3, 8, 1)
        assert r.indexes_count == 1
        texto = salida.read_text("utf-8")
        # Compacto, en una línea (34 MiB en vez de 57 con 100 000 columnas)
        assert texto.startswith('{"schema_version":"scavengr.catalog/v2"')
        assert texto.endswith("}\n") and texto.count("\n") == 1
        assert "\r" not in texto

    def test_avisa_los_no_extraidos_en_el_catalogo(self, tmp_path):
        cat = catalogo(
            tabla("public", "t", [col("id")], pk=["id"]),
            no_extraidos=[("function", "public.f")],
        )
        with fuente(cat):
            r = ExtractMetadata({"type": "postgresql", "host": "h"}).execute(
                str(tmp_path / "e.json")
            )
        (aviso,) = [w for w in r.warnings if "no extrae" in w]
        assert "unextracted" in aviso and "DBML" not in aviso

    def test_avisa_la_visibilidad_como_con_dbml(self, tmp_path):
        cat = catalogo(
            tabla("dbo", "t", [col("id")], pk=["id"]),
            avisos=[CatalogWarning(code="hidden_defaults", message="Ocultos")],
        )
        avisos = []
        for nombre in ("e.json", "e.dbml"):
            with fuente(cat):
                r = ExtractMetadata({"type": "mssql", "host": "h"}).execute(
                    str(tmp_path / nombre)
                )
            avisos.append([w for w in r.warnings if "Ocultos" in w])
        assert avisos[0] == avisos[1] != []


# ---------------------------------------------------------------------------- CLI


@pytest.fixture
def entorno_cli(monkeypatch, tmp_path):
    for var in [
        k for k in __import__("os").environ if k.startswith(("DB_", "SOURCE_"))
    ]:
        monkeypatch.delenv(var)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.chdir(tmp_path)
    paquete = logging.getLogger("scavengr")
    antes = list(paquete.handlers), paquete.level
    yield tmp_path
    paquete.handlers[:] = antes[0]
    paquete.setLevel(antes[1])


def _cli(capsys, *argv):
    codigo = cli.main(list(argv))
    salida = capsys.readouterr()
    return codigo, salida.out, salida.err


class TestCLI:
    def test_dictionary_json(self, entorno_cli, json_lab, capsys):
        codigo, out, err = _cli(
            capsys, "dictionary", "-i", str(json_lab), "-o", "d.xlsx"
        )
        assert codigo == 0, err
        assert "Diccionario generado: d.xlsx (8 entradas, EXCEL," in out

    def test_report_json(self, entorno_cli, json_lab, capsys):
        codigo, out, err = _cli(capsys, "report", "-i", str(json_lab), "-o", "r.json")
        assert codigo == 0, err
        assert "Informe generado: r.json (JSON, 3 tablas, 8 columnas," in out

    def test_validate_json(self, entorno_cli, json_lab, capsys):
        codigo, out, err = _cli(capsys, "validate", "-i", str(json_lab))
        assert codigo == 0, err
        assert f"Catálogo válido: {json_lab} (3 tablas, 1 relación)" in out

    def test_validate_json_invalido(self, entorno_cli, tmp_path, capsys):
        path = tmp_path / "x.json"
        path.write_text("{", "utf-8")
        codigo, _, err = _cli(capsys, "validate", "-i", str(path))
        assert codigo == 1
        assert f"Catálogo inválido: {path}" in err

    def test_json_que_no_existe(self, entorno_cli, capsys):
        codigo, _, err = _cli(capsys, "dictionary", "-i", "no.json", "-o", "d.json")
        assert codigo == 1 and "Catálogo no encontrado: no.json" in err

    def test_otra_extension_sigue_rechazada(self, entorno_cli, tmp_path, capsys):
        path = tmp_path / "x.txt"
        path.write_text("x", "utf-8")
        codigo, _, err = _cli(capsys, "dictionary", "-i", str(path), "-o", "d.json")
        assert codigo == 1 and ".json" in err

    def test_extract_json(self, entorno_cli, cat_lab, capsys):
        env = entorno_cli / "lab.env"
        env.write_text(
            "DB_TYPE=postgresql\nDB_HOST=h\nDB_NAME=scv\nDB_USER=u\nDB_PASSWORD=p\n",
            "utf-8",
        )
        with fuente(cat_lab):
            codigo, out, err = _cli(
                capsys, "extract", "--env-file", str(env), "-o", "esquema.json"
            )
        assert codigo == 0, err
        assert (
            "Catálogo generado: esquema.json (3 tablas, 8 columnas, 1 relación," in out
        )
        assert "DBML generado" not in out
        assert read_catalog_file(str(entorno_cli / "esquema.json")) == classify_catalog(
            cat_lab
        )
