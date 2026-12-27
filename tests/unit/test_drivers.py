"""Los drivers de Python de cada motor: qué falta y cómo instalarlo.

Vivían con los conectores de la 0.0.5 (``test_connector.py``); desde el PR 1g están en
``scavengr.infrastructure.source.drivers``, que usa la fuente de SQLAlchemy.

- N32: si el driver ODBC pedido no está instalado, el error lo dice y nombra los de
  SQL Server que hay, en lugar del IM002 crudo del administrador de ODBC.
- El driver instalado sin su biblioteca del sistema (pyodbc sin unixODBC) no es un
  driver que falta: pedir ``pip install`` sería falso.
"""

from unittest import mock

import pytest

from scavengr.infrastructure.source import drivers
from scavengr.utils.exceptions import ConnectionFailed, MissingDependency


def _pyodbc(instalados):
    falso = mock.MagicMock(name="pyodbc")
    falso.drivers.return_value = instalados
    return mock.patch.object(drivers.importlib, "import_module", return_value=falso)


class TestDriverODBC:
    def test_no_instalado_dice_cuales_hay(self):
        with (
            _pyodbc(
                [
                    "SQL Server",
                    "Microsoft Excel Driver (*.xls)",
                    "ODBC Driver 17 for SQL Server",
                ]
            ),
            pytest.raises(ConnectionFailed) as error,
        ):
            drivers.require_odbc_driver("ODBC Driver 18 for SQL Server")
        mensaje = str(error.value)
        assert "ODBC Driver 18 for SQL Server" in mensaje
        assert "no está instalado" in mensaje
        assert "SQL Server, ODBC Driver 17 for SQL Server" in mensaje
        assert "Excel" not in mensaje
        assert "scavengr info" in mensaje

    def test_ningun_driver_de_sql_server(self):
        with (
            _pyodbc(["Microsoft Access Driver (*.mdb)"]),
            pytest.raises(ConnectionFailed, match="ningún driver ODBC"),
        ):
            drivers.require_odbc_driver("ODBC Driver 18 for SQL Server")

    def test_instalado(self):
        with _pyodbc(["ODBC Driver 17 for SQL Server"]):
            drivers.require_odbc_driver("ODBC Driver 17 for SQL Server")

    def test_sin_lista_decide_el_driver(self):
        with _pyodbc(None):
            drivers.require_odbc_driver("x")


class TestDriverQueFalta:
    SIN_LIBODBC = ImportError(
        "dlopen(/x/pyodbc.so, 0x0002): Library not loaded: "
        "/opt/homebrew/opt/unixodbc/lib/libodbc.2.dylib\n  Referenced from: /x",
        name="pyodbc",
    )

    def test_instalado_sin_unixodbc(self):
        mensaje = str(drivers.driver_unavailable("mssql", self.SIN_LIBODBC))
        assert "instalado, pero no carga" in mensaje
        assert "libodbc.2.dylib Referenced from" in mensaje
        assert "unixODBC" in mensaje and "pip install" not in mensaje

    def test_no_instalado(self):
        error = ModuleNotFoundError("No module named 'psycopg2'", name="psycopg2")
        mensaje = str(drivers.driver_unavailable("postgresql", error))
        assert mensaje.startswith("Falta el driver de PostgreSQL (psycopg2)")
        assert 'pip install "scavengr[postgres]"' in mensaje

    def test_falta_un_modulo_del_que_depende(self):
        error = ModuleNotFoundError("No module named 'otro'", name="otro")
        assert str(drivers.driver_unavailable("mysql", error)) == (
            "El driver de MySQL/MariaDB está instalado, pero no carga: "
            "falta el módulo otro"
        )

    def test_es_missing_dependency(self):
        assert isinstance(drivers.driver_unavailable("mysql", None), MissingDependency)
