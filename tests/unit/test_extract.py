"""Tests unitarios para application/extract.py

El caso de uso lee la base con la fuente de SQLAlchemy (``scan``) y escribe el DBML a
partir del catálogo. Aquí la fuente es falsa (``tests/unit/fuente_falsa.py``); la
real se prueba contra el laboratorio.
"""

import pytest

from scavengr.application.classification import classify_catalog
from scavengr.application.extract import ExtractionResult, ExtractMetadata
from scavengr.utils.exceptions import (
    ConnectionFailed,
    MissingDependency,
    ProcessingError,
)
from tests.unit.fuente_falsa import catalogo, col, fk, fuente, indice, tabla

PG = {
    "type": "postgresql",
    "host": "localhost",
    "port": 5432,
    "name": "test_db",
    "user": "test_user",
    "password": "test_pass",
}
MYSQL = {**PG, "type": "mysql", "port": 3306}
MSSQL = {**PG, "type": "mssql", "port": 1433, "name": "TestDB"}
GENERACION = {"source_system": {"name": "TestSystem", "version": "1.0.0"}}

USERS = tabla(
    "public",
    "users",
    [
        col("id", nullable=False),
        col("email", "character varying(255)", nullable=False),
        col("created_at", "timestamp without time zone", default="CURRENT_TIMESTAMP"),
    ],
    pk=["id"],
    indices=[indice("idx_users_email", ["email"], unique=True, method="btree")],
)


def _extraer(tmp_path, cat, config=PG, generacion=GENERACION, nombre="e.dbml", **kw):
    salida = tmp_path / nombre
    with fuente(cat, **kw) as llamadas:
        result = ExtractMetadata(config, generacion).execute(str(salida))
    dbml = salida.read_text(encoding="utf-8") if salida.exists() else ""
    return result, dbml, llamadas


class TestExtractMetadata:
    def test_extract_postgresql_success(self, tmp_path):
        result, dbml, llamadas = _extraer(tmp_path, catalogo(USERS))

        assert result.success is True
        assert result.output_path == str(tmp_path / "e.dbml")
        assert result.tables_count == 1
        assert result.columns_count == 3
        assert result.indexes_count == 1
        assert result.error_message is None
        assert result.file_size == len(dbml.encode("utf-8"))
        assert "Table public.users {" in dbml
        # El Engine sale de la configuración, se escanea y se libera
        assert llamadas["config"] is PG
        assert llamadas["scan"].call_args.args == (llamadas["engine"],)
        llamadas["engine"].dispose.assert_called_once()

    def test_extract_mysql_success(self, tmp_path):
        cat = catalogo(
            tabla(
                "test_db",
                "users",
                [col("id", "int", nullable=False), col("username", "varchar(100)")],
                pk=["id"],
            ),
            motor="mysql",
            base="test_db",
        )
        result, dbml, _ = _extraer(tmp_path, cat, MYSQL)

        assert result.success is True
        assert result.tables_count == 1
        assert result.columns_count == 2
        assert "username varchar(100)" in dbml

    def test_extract_mssql_success(self, tmp_path):
        cat = catalogo(
            tabla(
                "dbo",
                "employees",
                [
                    col("EmployeeID", "int", nullable=False),
                    col("FirstName", "nvarchar(50)"),
                ],
                pk=["EmployeeID"],
                indices=[indice("IX_employees", ["FirstName"], method="nonclustered")],
            ),
            motor="mssql",
            base="TestDB",
        )
        result, dbml, _ = _extraer(tmp_path, cat, MSSQL, read_only=False)

        assert result.success is True
        assert result.tables_count == 1
        assert result.columns_count == 2
        assert result.read_only_session is False
        assert "Table dbo.employees {" in dbml

    def test_extract_connection_error(self, tmp_path):
        error = ConnectionFailed("No se pudo conectar a PostgreSQL: timeout")
        result, _, llamadas = _extraer(tmp_path, None, error=error)

        assert result.success is False
        assert result.error_message == "No se pudo conectar a PostgreSQL: timeout"
        assert result.tables_count == 0
        assert result.catalog is None
        assert not (tmp_path / "e.dbml").exists()
        llamadas["engine"].dispose.assert_called_once()

    def test_falta_el_driver(self, tmp_path, monkeypatch):
        def sin_driver(config):
            raise MissingDependency("Falta el driver de PostgreSQL. Instálalo con: …")

        monkeypatch.setattr(
            "scavengr.application.extract.create_engine_from_config", sin_driver
        )
        result = ExtractMetadata(PG).execute(str(tmp_path / "e.dbml"))

        assert result.success is False
        assert result.error_message.startswith("Falta el driver de PostgreSQL")

    def test_extract_scanner_error(self, tmp_path):
        error = ProcessingError("la extracción", "permission denied for pg_class")
        result, _, llamadas = _extraer(tmp_path, None, error=error)

        assert result.success is False
        assert "permission denied for pg_class" in result.error_message
        # El Engine se libera también con error
        llamadas["engine"].dispose.assert_called_once()

    def test_extract_with_relationships(self, tmp_path):
        cat = catalogo(
            tabla(
                "public",
                "posts",
                [col("id", nullable=False), col("user_id", nullable=False)],
                pk=["id"],
                fks=[fk(["user_id"], "public", "users", ["id"], "fk_posts_user")],
            ),
            tabla("public", "users", [col("id", nullable=False)], pk=["id"]),
        )
        result, dbml, _ = _extraer(tmp_path, cat)

        assert result.success is True
        assert result.tables_count == 2
        assert result.relationships_count == 1
        assert "user_id integer [not null, ref: > public.users.id]" in dbml

    def test_extract_filters_self_references(self, tmp_path):
        """Una FK hacia sus propias columnas no va como Ref (DBML no la admite), pero no
        se calla: queda comentada en el DBML y el resultado la avisa."""
        cat = catalogo(
            tabla(
                "public",
                "departments",
                [col("id", nullable=False), col("parent_id")],
                pk=["id"],
                fks=[fk(["id"], "public", "departments", ["id"], "fk_self_ref")],
            )
        )
        result, dbml, _ = _extraer(tmp_path, cat)

        assert result.success is True
        assert result.tables_count == 1
        assert result.relationships_count == 1
        assert any("fk_self_ref" in w for w in result.warnings)
        assert (
            "// Ref fk_self_ref: public.departments.id > public.departments.id" in dbml
        )
        assert "[ref:" not in dbml

    def test_extract_creates_output_directory(self, tmp_path):
        result, _, _ = _extraer(
            tmp_path, catalogo(USERS), nombre="subdir/nested/output.dbml"
        )

        assert result.success is True
        assert (tmp_path / "subdir" / "nested" / "output.dbml").exists()

    def test_extract_without_generation_config(self, tmp_path):
        result, dbml, _ = _extraer(tmp_path, catalogo(USERS), generacion=None)

        assert result.success is True
        assert 'Project "Unknown"' in dbml

    def test_extract_empty_database(self, tmp_path):
        result, dbml, _ = _extraer(tmp_path, catalogo())

        assert result.success is True
        assert result.tables_count == 0
        assert result.columns_count == 0
        assert result.relationships_count == 0
        assert any("No se encontró ninguna tabla" in w for w in result.warnings)
        assert "No se encontró ninguna tabla" in dbml

    def test_extract_with_multiple_indexes(self, tmp_path):
        cat = catalogo(
            tabla(
                "public",
                "users",
                [
                    col("id", nullable=False),
                    col("email", "character varying(255)", nullable=False),
                    col("username", "character varying(100)", nullable=False),
                ],
                pk=["id"],
                indices=[
                    indice("idx_email", ["email"], unique=True, method="btree"),
                    indice("idx_username", ["username"], method="btree"),
                    indice("idx_email_username", ["email", "username"], method="btree"),
                ],
            )
        )
        result, dbml, _ = _extraer(tmp_path, cat)

        assert result.success is True
        assert result.indexes_count == 3
        assert "(email, username) [type: btree, name: 'idx_email_username']" in dbml

    def test_extract_normalizes_index_types(self, tmp_path):
        cat = catalogo(
            tabla(
                "test_db",
                "users",
                [col("id", "int", nullable=False)],
                pk=["id"],
                indices=[
                    indice("idx1", ["id"], unique=True, method="btree"),
                    indice("idx2", ["id"], method="hash"),
                    indice("idx3", ["id"], method="fulltext"),
                ],
            ),
            motor="mysql",
            base="test_db",
        )
        result, dbml, _ = _extraer(tmp_path, cat, MYSQL)

        assert result.success is True
        assert result.indexes_count == 3
        assert "(id) [type: btree, unique, name: 'idx1']" in dbml
        assert "(id) [type: hash, name: 'idx2']" in dbml
        assert "(id) [name: 'idx3', note: 'tipo en la base: fulltext']" in dbml

    def test_indice_por_expresion(self, tmp_path):
        cat = catalogo(
            tabla(
                "ventas",
                "pedidos",
                [col("id", nullable=False), col("estado", "character varying(20)")],
                pk=["id"],
                indices=[
                    indice(
                        "idx_ped_lower",
                        [("expr", "lower(estado::text)")],
                        method="btree",
                    )
                ],
            )
        )
        _, dbml, _ = _extraer(tmp_path, cat)

        assert "`lower(estado::text)`" in dbml

    def test_el_progreso_llega_a_la_fuente(self, tmp_path):
        pasos: list[str] = []
        with fuente(catalogo(USERS)) as llamadas:
            ExtractMetadata(PG, progress=pasos.append).execute(str(tmp_path / "e.dbml"))

        assert llamadas["scan"].call_args.kwargs["progress"] == pasos.append
        assert pasos[0] == "Conectando a postgresql en localhost…"
        assert pasos[-1] == "Escribiendo el DBML…"


class TestCatalogoYSeguridad:
    def test_el_resultado_trae_el_catalogo_de_la_fuente(self, tmp_path):
        cat = catalogo(USERS)
        result, _, _ = _extraer(tmp_path, cat)

        # El de la fuente, con la clasificación de cada columna (D4)
        assert result.catalog == classify_catalog(cat)

    def test_avisos_de_seguridad_y_solo_lectura(self, tmp_path):
        aviso = "El usuario de la conexión puede escribir en la base."
        result, _, _ = _extraer(
            tmp_path, catalogo(USERS), read_only=False, seguridad=[aviso]
        )

        assert result.security_warnings == [aviso]
        assert result.read_only_session is False

    def test_sesion_de_solo_lectura(self, tmp_path):
        result, _, _ = _extraer(tmp_path, catalogo(USERS))

        assert result.read_only_session is True
        assert result.security_warnings == []


class TestExtractionResult:
    def test_extraction_result_dataclass(self):
        result = ExtractionResult(
            success=True,
            output_path="/tmp/test.dbml",
            tables_count=5,
            columns_count=25,
            relationships_count=10,
            indexes_count=8,
            file_size=4096,
        )

        assert result.success is True
        assert result.output_path == "/tmp/test.dbml"
        assert result.tables_count == 5
        assert result.columns_count == 25
        assert result.relationships_count == 10
        assert result.indexes_count == 8
        assert result.file_size == 4096
        assert result.error_message is None
        assert result.catalog is None

    def test_extraction_result_with_error(self):
        result = ExtractionResult(success=False, error_message="Connection timeout")

        assert result.success is False
        assert result.error_message == "Connection timeout"
        assert result.tables_count == 0
        assert result.output_path == ""


@pytest.mark.parametrize("atributo", ["connector", "scanner"])
def test_sin_conector_ni_escaner_viejos(atributo):
    """La extracción ya no pasa por los conectores ni los escáneres de la 0.0.5."""
    assert not hasattr(ExtractMetadata(PG), atributo)
