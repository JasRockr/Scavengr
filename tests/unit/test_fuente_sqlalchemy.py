"""La fuente con SQLAlchemy, sin base de datos (PR 1c).

F2: la URL se arma por partes y la contraseña nunca aparece en ``str``/``repr``;
ninguna parte del paquete usa ``odbc_connect``. N15: la sesión se abre en solo
lectura y, si no se puede, queda el aviso. F1: ``referred_schema=None`` es el esquema
por defecto de la conexión.
"""

import ast
import sys
import tomllib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scavengr.infrastructure.source import engine as engine_mod
from scavengr.infrastructure.source import inspector as inspector_mod
from scavengr.infrastructure.source.engine import build_url, create_engine_from_config
from scavengr.utils.exceptions import (
    ConnectionFailed,
    MissingDependency,
    UnsupportedSource,
)

RAIZ = Path(__file__).resolve().parents[2]
CLAVE = "Lect0r!;x=1}{"


def _config(tipo, **extra):
    config = {
        "type": tipo,
        "host": "db.ejemplo",
        "port": None,
        "name": "scv",
        "user": "lector",
        "password": CLAVE,
    }
    config.update(extra)
    return config


class TestURLPorPartes:
    @pytest.mark.parametrize(
        "tipo, driver, puerto",
        [
            ("postgresql", "postgresql+psycopg2", 5432),
            ("mysql", "mysql+mysqlconnector", 3306),
        ],
    )
    def test_puerto_por_defecto_y_sin_contrasena_visible(self, tipo, driver, puerto):
        url = build_url(_config(tipo))
        assert url.drivername == driver
        assert url.port == puerto
        assert url.password == CLAVE
        assert CLAVE not in str(url) and CLAVE not in repr(url)
        assert "***" in str(url)

    def test_respeta_un_puerto_no_estandar(self):
        assert build_url(_config("postgresql", port=5433)).port == 5433

    def test_mssql_con_driver_y_opciones_en_la_query(self):
        url = build_url(
            _config(
                "mssql",
                port=14333,
                driver="ODBC Driver 18 for SQL Server",
                encrypt="yes",
                trust_server_certificate="yes",
            )
        )
        assert url.drivername == "mssql+pyodbc"
        assert url.query == {
            "driver": "ODBC Driver 18 for SQL Server",
            "Encrypt": "yes",
            "TrustServerCertificate": "yes",
        }
        assert "odbc_connect" not in url.query
        assert CLAVE not in str(url)

    def test_mssql_escapa_la_contrasena_en_la_cadena_odbc(self):
        # Sin unixODBC (runner de macOS) pyodbc da ImportError, no ModuleNotFoundError
        pytest.importorskip("pyodbc", exc_type=ImportError)
        from sqlalchemy.dialects.mssql.pyodbc import MSDialect_pyodbc

        url = build_url(_config("mssql", port=14333, driver="ODBC Driver 18"))
        (cadena,), _ = MSDialect_pyodbc().create_connect_args(url)
        # A6: el ; y las llaves de la contraseña no cortan la cadena ODBC
        assert "PWD={Lect0r!;x=1}}{};" in cadena + ";"
        assert "Server=db.ejemplo,14333" in cadena

    def test_mssql_instancia_con_nombre_sin_puerto(self):
        url = build_url(_config("mssql", host=r"srv\SQLEXPRESS"))
        assert url.host == r"srv\SQLEXPRESS"
        assert url.port is None

    def test_motor_no_soportado(self):
        with pytest.raises(UnsupportedSource):
            build_url(_config("oracle"))


class TestCrearEngine:
    def test_repr_del_engine_sin_contrasena(self):
        pytest.importorskip("psycopg2")
        engine = create_engine_from_config(_config("postgresql"))
        try:
            assert CLAVE not in repr(engine)
            assert CLAVE not in str(engine.url)
        finally:
            engine.dispose()

    def test_falta_el_driver_de_python(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "psycopg2", None)
        with pytest.raises(MissingDependency, match=r"scavengr\[postgres\]"):
            create_engine_from_config(_config("postgresql"))

    def test_driver_instalado_que_no_carga(self, monkeypatch):
        # pyodbc instalado sin unixODBC: pedir que se instale el paquete sería falso
        import importlib

        def sin_libodbc(name, *args, **kwargs):
            raise ImportError(
                "dlopen(/x/pyodbc.so, 0x0002): Library not loaded: "
                "/opt/homebrew/opt/unixodbc/lib/libodbc.2.dylib\n"
                "  Referenced from: /x/pyodbc.so",
                name=name,
            )

        monkeypatch.setattr(importlib, "import_module", sin_libodbc)
        with pytest.raises(MissingDependency) as exc:
            create_engine_from_config(_config("mssql"))
        mensaje = str(exc.value)
        assert "instalado, pero no carga" in mensaje
        assert "libodbc.2.dylib Referenced from" in mensaje
        assert "unixODBC" in mensaje
        assert "pip install" not in mensaje

    def test_falta_un_modulo_del_que_depende_el_driver(self, monkeypatch):
        import importlib

        def sin_dependencia(name, *args, **kwargs):
            raise ModuleNotFoundError("No module named 'otro'", name="otro")

        monkeypatch.setattr(importlib, "import_module", sin_dependencia)
        with pytest.raises(MissingDependency, match="falta el módulo otro"):
            create_engine_from_config(_config("postgresql"))

    def test_falta_el_driver_odbc(self, monkeypatch):
        pyodbc = pytest.importorskip("pyodbc", exc_type=ImportError)
        monkeypatch.setattr(pyodbc, "drivers", lambda: ["SQL Server"])
        with pytest.raises(ConnectionFailed, match="no está instalado"):
            create_engine_from_config(
                _config("mssql", driver="ODBC Driver 99 for SQL Server")
            )


class TestSoloLectura:
    def test_postgresql_abre_la_sesion_en_solo_lectura(self):
        dbapi = MagicMock()
        record = MagicMock(info={})
        engine_mod._read_only_postgresql(dbapi, record)
        dbapi.set_session.assert_called_once_with(readonly=True)
        assert record.info[engine_mod.READ_ONLY_KEY] is True

    def test_mysql_abre_la_sesion_en_solo_lectura(self):
        dbapi = MagicMock()
        record = MagicMock(info={})
        engine_mod._read_only_mysql(dbapi, record)
        cursor = dbapi.cursor.return_value
        cursor.execute.assert_called_once_with("SET SESSION TRANSACTION READ ONLY")
        assert record.info[engine_mod.READ_ONLY_KEY] is True

    def test_si_falla_queda_el_aviso(self):
        dbapi = MagicMock()
        dbapi.set_session.side_effect = RuntimeError("no se puede")
        record = MagicMock(info={})
        engine_mod._read_only_postgresql(dbapi, record)
        assert record.info[engine_mod.READ_ONLY_KEY] is False
        aviso = record.info[engine_mod.READ_ONLY_WARNING_KEY]
        assert "No se pudo abrir la sesión en modo de solo lectura" in aviso
        assert "no se puede" in aviso


class TestF1:
    def test_referred_schema_none_es_el_esquema_por_defecto(self):
        fk = {
            "name": "fk_cli",
            "constrained_columns": ["cliente_id"],
            "referred_schema": None,
            "referred_table": "clientes",
            "referred_columns": ["id"],
        }
        resultado = inspector_mod._foreign_key(fk, default_schema="public")
        assert resultado.referred_schema == "public"
        assert resultado.columns == ["cliente_id"]

    def test_referred_schema_explicito_se_respeta(self):
        fk = {
            "name": None,
            "constrained_columns": ["a", "b"],
            "referred_schema": "ventas",
            "referred_table": "items",
            "referred_columns": ["a", "b"],
        }
        resultado = inspector_mod._foreign_key(fk, default_schema="public")
        assert resultado.referred_schema == "ventas"
        assert resultado.referred_columns == ["a", "b"]


class TestNoExtraidos:
    def test_sale_de_la_lista_solo_lo_que_el_catalogo_tiene(self):
        from scavengr.catalog import Column, Table

        tablas = [
            Table(
                schema_name="public",
                name="clientes",
                comment="Maestro",
                columns=[
                    Column(name="id", position=1, type="integer", nullable=False),
                    Column(
                        name="email",
                        position=2,
                        type="text",
                        nullable=True,
                        comment="Correo",
                    ),
                ],
            ),
            Table(
                schema_name="ventas",
                name="v_resumen",
                kind="view",
                columns=[Column(name="n", position=1, type="bigint", nullable=True)],
            ),
        ]
        objetos = [
            ("comentario", "public.clientes"),
            ("comentario", "public.clientes.email"),
            ("vista", "ventas.v_resumen"),
            # Sin lugar en el catálogo: siguen avisados (sin silencios)
            ("comentario", "public.clientes.id"),
            ("comentario", "ventas.mv_total"),
            ("vista materializada", "ventas.mv_total"),
            ("función", "public.calcular"),
        ]
        assert inspector_mod._unextracted(objetos, tablas) == [
            ("comentario", "public.clientes.id"),
            ("comentario", "ventas.mv_total"),
            ("vista materializada", "ventas.mv_total"),
            ("función", "public.calcular"),
        ]


def test_ningun_modulo_usa_odbc_connect():
    # F2: odbc_connect lleva la cadena con PWD y str(url) la mostraría. Solo se admite
    # en una comparación: la que lo rechaza en una URL ajena (sg.scan, PR 1f)
    usos = []
    for archivo in (RAIZ / "scavengr").rglob("*.py"):
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        comparados = {
            id(hijo)
            for nodo in ast.walk(arbol)
            if isinstance(nodo, ast.Compare)
            for hijo in ast.walk(nodo)
        }
        for nodo in ast.walk(arbol):
            if (
                isinstance(nodo, ast.Constant)
                and nodo.value == "odbc_connect"
                and id(nodo) not in comparados
            ):
                usos.append(f"{archivo.relative_to(RAIZ)}:{nodo.lineno}")
    assert usos == []


def test_sqlalchemy_es_dependencia_con_rango():
    datos = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    deps = datos["project"]["dependencies"]
    assert "sqlalchemy>=2.0,<3" in deps


class TestConsultasDeLectura:
    """[N15] La primera barrera también en la fuente nueva: solo ``SELECT``."""

    @pytest.mark.parametrize(
        "consulta",
        [
            "UPDATE public.clientes SET id = id WHERE 1 = 0",
            "  -- comentario\n DELETE FROM t",
            "",
        ],
    )
    def test_rechaza_lo_que_no_es_select_sin_enviarlo(self, consulta):
        from scavengr.infrastructure.source.native import ConnectionQueries
        from scavengr.utils.exceptions import ProcessingError

        conexion = MagicMock()
        with pytest.raises(ProcessingError, match="solo ejecuta consultas de lectura"):
            ConnectionQueries(conexion).execute_query(consulta)
        conexion.exec_driver_sql.assert_not_called()

    def test_select_con_parametros_devuelve_tuplas(self):
        from scavengr.infrastructure.source.native import ConnectionQueries

        conexion = MagicMock()
        conexion.exec_driver_sql.return_value.fetchall.return_value = [["a", 1]]
        filas = ConnectionQueries(conexion).execute_query("SELECT ?, ?", ["x", 2])
        assert filas == [("a", 1)]
        conexion.exec_driver_sql.assert_called_once_with("SELECT ?, ?", ("x", 2))

    def test_error_del_motor_es_processing_error(self):
        from sqlalchemy.exc import DBAPIError

        from scavengr.infrastructure.source.native import ConnectionQueries
        from scavengr.utils.exceptions import ProcessingError

        conexion = MagicMock()
        conexion.exec_driver_sql.side_effect = DBAPIError(
            "SELECT 1", None, Exception("permission denied")
        )
        with pytest.raises(ProcessingError, match="permission denied"):
            ConnectionQueries(conexion).execute_query("SELECT 1")
