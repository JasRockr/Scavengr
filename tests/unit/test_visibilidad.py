"""[C3][N11][N14][N30] PK por (schema, table) y avisos explícitos cuando la visibilidad
es incompleta, también en el DBML."""

from unittest import mock

import pytest

from scavengr import cli
from scavengr.application import ExtractMetadata
from scavengr.application.extract import ExtractionResult
from scavengr.infrastructure.database.base_scanner import MetadataScanner
from scavengr.infrastructure.database.scanners import MSSQLScanner

CONFIG = {
    "type": "postgresql",
    "host": "h",
    "port": 5432,
    "name": "scv",
    "user": "u",
    "password": "p",
}

# Dos `clientes` en esquemas distintos: la PK de una no debe marcar la otra
COLUMNAS = [
    ("public", "clientes", "id", "integer", None, None, "NO", None),
    ("rrhh", "clientes", "id", "integer", None, None, "NO", None),
    ("rrhh", "clientes", "codigo", "integer", None, None, "NO", None),
]


class _Escaner(MetadataScanner):
    """Escáner concreto mínimo: devuelve las filas que se le pasan."""

    def __init__(self, columnas=(), pks=(), fks=(), indices=()):
        super().__init__(mock.MagicMock())
        self.filas = {
            "columnas": list(columnas),
            "pks": list(pks),
            "fks": list(fks),
            "indices": list(indices),
        }

    def get_columns(self):
        return self.filas["columnas"]

    def get_primary_keys(self):
        return self.filas["pks"]

    def get_foreign_keys(self):
        return self.filas["fks"]

    def get_indexes(self):
        return self.filas["indices"]


def _scanner(columnas=COLUMNAS, pks=(), avisos=()):
    scanner = mock.MagicMock()
    scanner.get_tables.return_value = []
    scanner.get_columns.return_value = list(columnas)
    scanner.get_primary_keys.return_value = list(pks)
    scanner.get_foreign_keys.return_value = []
    scanner.get_indexes.return_value = []
    scanner.get_visibility_warnings.return_value = list(avisos)
    return scanner


def _ejecutar(scanner, tmp_path):
    with (
        mock.patch("scavengr.application.extract.create_connector"),
        mock.patch("scavengr.application.extract.create_scanner", return_value=scanner),
    ):
        use_case = ExtractMetadata(CONFIG)
        result = use_case.execute(str(tmp_path / "e.dbml"))
        use_case._connect()
        schema = use_case._normalize_to_domain_entities(
            use_case._extract_raw_metadata()
        )
    return result, schema


class TestPkPorEsquema:
    """[C3] La PK se asocia por (schema, table), nunca por el nombre de la tabla."""

    def test_pk_de_rrhh_no_marca_public(self, tmp_path):
        result, schema = _ejecutar(
            _scanner(pks=[("rrhh", "clientes", "codigo", 1)]), tmp_path
        )

        pks = {(t.schema, c.name) for t in schema.tables for c in t.columns if c.is_pk}
        assert pks == {("rrhh", "codigo")}


class TestAvisos:
    def test_resultado_trae_avisos(self):
        assert ExtractionResult(success=True).warnings == []

    def test_tablas_sin_ninguna_pk_visible(self, tmp_path):
        result, _ = _ejecutar(_scanner(pks=[]), tmp_path)

        assert result.success is True
        assert any("llave primaria" in w for w in result.warnings), result.warnings

    def test_ninguna_tabla_visible(self, tmp_path):
        result, _ = _ejecutar(_scanner(columnas=[]), tmp_path)

        assert any("ninguna tabla" in w for w in result.warnings), result.warnings

    def test_avisos_del_escaner_llegan_al_resultado(self, tmp_path):
        aviso = (
            "No se ven los valores por defecto de 1 columna (dbo.t.c): "
            "falta el permiso VIEW DEFINITION."
        )
        result, _ = _ejecutar(
            _scanner(pks=[("public", "clientes", "id", 1)], avisos=[aviso]), tmp_path
        )

        assert aviso in result.warnings

    def test_sin_avisos_cuando_todo_se_ve(self, tmp_path):
        result, _ = _ejecutar(_scanner(pks=[("public", "clientes", "id", 1)]), tmp_path)

        assert result.warnings == []

    def test_escaner_base_sin_avisos(self):
        assert _Escaner().get_visibility_warnings() == []


class TestAvisosEnElDbml:
    """[N30] Lo que no se pudo ver va también comentado en el DBML, no solo en el
    resultado: quien recibe el archivo sin la consola sabe que está incompleto."""

    ENCABEZADO = "// Avisos de visibilidad: este DBML puede estar incompleto."

    @staticmethod
    def _dbml(tmp_path):
        return (tmp_path / "e.dbml").read_text(encoding="utf-8-sig")

    def test_avisos_del_escaner_van_comentados(self, tmp_path):
        aviso = (
            "No se ven los valores por defecto de 1 columna (dbo.t.c): "
            "falta el permiso VIEW DEFINITION."
        )
        _ejecutar(
            _scanner(pks=[("public", "clientes", "id", 1)], avisos=[aviso]), tmp_path
        )

        lineas = self._dbml(tmp_path).splitlines()
        assert self.ENCABEZADO in lineas
        assert f"//   {aviso}" in lineas

    def test_sin_pk_visible_va_comentado(self, tmp_path):
        result, _ = _ejecutar(_scanner(pks=[]), tmp_path)

        aviso = next(w for w in result.warnings if "llave primaria" in w)
        assert f"//   {aviso}" in self._dbml(tmp_path).splitlines()

    def test_aviso_de_varias_lineas_queda_comentado_entero(self, tmp_path):
        _ejecutar(
            _scanner(
                pks=[("public", "clientes", "id", 1)], avisos=["primera\nsegunda"]
            ),
            tmp_path,
        )

        lineas = self._dbml(tmp_path).splitlines()
        assert "//   primera" in lineas and "//   segunda" in lineas
        assert "segunda" not in [linea.strip() for linea in lineas]

    def test_sin_avisos_no_hay_bloque(self, tmp_path):
        _ejecutar(_scanner(pks=[("public", "clientes", "id", 1)]), tmp_path)

        assert "Avisos de visibilidad" not in self._dbml(tmp_path)


class TestAvisoMssql:
    """[N11]"""

    @staticmethod
    def _connector(defaults_ocultos=(), permisos=(0, 0, 0, 0, 0)):
        """Responde según la consulta: defaults ocultos o permisos de escritura."""
        connector = mock.MagicMock()

        def responder(query, params=None):
            if "HAS_PERMS_BY_NAME" in query:
                return [(p,) for p in permisos]
            return list(defaults_ocultos)

        connector.execute_query.side_effect = responder
        return connector

    def test_default_oculto(self):
        connector = self._connector(
            [("dbo", "clientes", "saldo"), ("ventas", "pedidos", "estado")]
        )

        avisos = MSSQLScanner(connector).get_visibility_warnings()

        assert len(avisos) == 1
        assert "VIEW DEFINITION" in avisos[0]
        assert (
            "dbo.clientes.saldo" in avisos[0] and "ventas.pedidos.estado" in avisos[0]
        )

    def test_sin_default_oculto(self):
        assert MSSQLScanner(self._connector()).get_visibility_warnings() == []

    def test_usuario_que_puede_escribir(self):
        """[N15] SQL Server no tiene sesión de solo lectura: aviso de seguridad,
        aparte."""
        scanner = MSSQLScanner(self._connector(permisos=(1, 1, 1, 0, 0)))

        avisos = scanner.get_security_warnings()

        assert len(avisos) == 1
        assert "puede escribir" in avisos[0] and "INSERT, UPDATE, DELETE" in avisos[0]
        assert "ALTER" not in avisos[0]
        assert scanner.get_visibility_warnings() == []

    def test_usuario_de_solo_lectura_sin_aviso_de_seguridad(self):
        assert MSSQLScanner(self._connector()).get_security_warnings() == []


class TestCli:
    def test_extract_muestra_cada_aviso_una_vez(self, capsys, monkeypatch):
        aviso = "Ninguna de las 2 tablas tiene llave primaria visible."
        resultado = ExtractionResult(
            success=True, output_path="e.dbml", tables_count=2, warnings=[aviso]
        )
        monkeypatch.setattr(
            "scavengr.config.env_config.EnvConfigManager.validate_config",
            lambda self: {"valid": True, "issues": [], "warnings": []},
        )
        monkeypatch.setattr(
            "scavengr.config.env_config.EnvConfigManager.get_db_config",
            lambda self: dict(CONFIG),
        )
        # Sin depender del .env de quien corre las pruebas
        monkeypatch.setattr(
            "scavengr.config.env_config.EnvConfigManager.retired_warnings",
            lambda self: [],
        )
        with mock.patch("scavengr.application.ExtractMetadata") as uso:
            uso.return_value.execute.return_value = resultado
            codigo = cli.main(["extract", "-o", "e.dbml"])
        salida = capsys.readouterr()

        assert codigo == 0
        assert salida.err.count(aviso) == 1
        assert "Aviso:" in salida.err


class TestCliSeguridad:
    """[N15] Los avisos de seguridad van en un recuadro, al final."""

    def _ejecutar(self, capsys, monkeypatch, resultado):
        monkeypatch.setattr(
            "scavengr.config.env_config.EnvConfigManager.validate_config",
            lambda self: {"valid": True, "issues": [], "warnings": []},
        )
        monkeypatch.setattr(
            "scavengr.config.env_config.EnvConfigManager.get_db_config",
            lambda self: dict(CONFIG),
        )
        # Sin depender del .env de quien corre las pruebas
        monkeypatch.setattr(
            "scavengr.config.env_config.EnvConfigManager.retired_warnings",
            lambda self: [],
        )
        with mock.patch("scavengr.application.ExtractMetadata") as uso:
            uso.return_value.execute.return_value = resultado
            codigo = cli.main(["extract", "-o", "e.dbml"])
        return codigo, capsys.readouterr()

    def test_recuadro_al_final(self, capsys, monkeypatch):
        aviso = "El usuario de la conexión puede escribir en la base (INSERT)."
        resultado = ExtractionResult(
            success=True,
            output_path="e.dbml",
            security_warnings=[aviso],
            read_only_session=False,
        )

        codigo, salida = self._ejecutar(capsys, monkeypatch, resultado)
        lineas = salida.err.strip().splitlines()

        assert codigo == 0
        assert lineas[0].startswith("+====") and lineas[-1].startswith("+====")
        assert "AVISO DE SEGURIDAD" in lineas[1]
        assert aviso in salida.err
        assert len({len(linea) for linea in lineas}) == 1, (
            "todas las líneas del recuadro miden lo mismo"
        )
        assert "Sesión de solo lectura" not in salida.out

    def test_sesion_de_solo_lectura_se_confirma(self, capsys, monkeypatch):
        resultado = ExtractionResult(
            success=True, output_path="e.dbml", read_only_session=True
        )

        _, salida = self._ejecutar(capsys, monkeypatch, resultado)

        assert (
            "Sesión de solo lectura: Scavengr no puede modificar la base." in salida.out
        )
        assert "AVISO DE SEGURIDAD" not in salida.err


class TestSchemaInfo:
    """[N14] get_schema_info agrupa por schema.tabla."""

    @pytest.fixture
    def scanner(self):
        return _Escaner(
            columnas=COLUMNAS,
            pks=[("public", "clientes", "id", 1), ("rrhh", "clientes", "codigo", 1)],
            fks=[("fk_x", "rrhh", "clientes", "id", "public", "clientes", "id", 1)],
        )

    def test_dos_tablas_con_el_mismo_nombre(self, scanner):
        info = {
            f"{t['schema']}.{t['table']}": t
            for t in scanner.get_schema_info()["tables"]
        }

        assert set(info) == {"public.clientes", "rrhh.clientes"}
        assert info["public.clientes"]["primary_key"] == ["id"]
        assert info["rrhh.clientes"]["primary_key"] == ["codigo"]
        assert info["rrhh.clientes"]["foreign_keys"] == [
            {
                "name": "fk_x",
                "columns": ["id"],
                "references_table": "public.clientes",
                "references_columns": ["id"],
            }
        ]
        assert info["public.clientes"]["foreign_keys"] == []
