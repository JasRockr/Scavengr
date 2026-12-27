"""[1g] La API pública de la 0.5.0: lo obsoleto o sin uso de la 0.0.5 se quita.

Decisiones del autor (27 dic 2026, regla alfa: cambio en el CHANGELOG con cómo
migrar):

- La pila de base de datos de la 0.0.5 (conectores por motor, ``create_connector``,
  ``create_scanner``, ``ConnectionManager``, métodos de escáner sin uso) y las
  interfaces ``IFormatter``/``IParser``/``IExporter``/``IMetadataScanner``: fuera. La
  extracción usa ``sg.scan``. Los escáneres quedan como detalle interno de la fuente.
- La caché en pickle (N37): fuera; cargar un pickle puede ejecutar código.
- ``ConfigManager``, los getters de valores fijos, ``load_env_config``,
  ``get_database_config``, ``provide_user_feedback``, constantes sin uso y
  ``MetadataCache.get_cache_info``: fuera. Las variables retiradas del ``.env`` se
  siguen avisando.
- Los nombres de primer nivel de la 0.0.5 siguen con aviso hasta la 0.6
  (``tests/unit/test_fachada.py``).
"""

import importlib
import warnings

import pytest

from scavengr.infrastructure.cache.metadata_cache import MetadataCache
from scavengr.utils import exceptions as E


@pytest.mark.parametrize(
    "modulo, nombre",
    [
        ("scavengr.infrastructure.database", "create_connector"),
        ("scavengr.infrastructure.database", "create_scanner"),
        ("scavengr.infrastructure.database", "PostgreSQLConnector"),
        ("scavengr.infrastructure.database", "MySQLConnector"),
        ("scavengr.infrastructure.database", "MSSQLConnector"),
        ("scavengr.infrastructure.database", "SQLServerConnector"),
        ("scavengr.infrastructure.database.connector", "ConnectionManager"),
        ("scavengr.infrastructure.database.connector", "create_connector"),
        ("scavengr.infrastructure.database.connector", "driver_unavailable"),
        ("scavengr.infrastructure.database.scanners", "create_scanner"),
        ("scavengr.core", "IFormatter"),
        ("scavengr.core", "IParser"),
        ("scavengr.core", "IExporter"),
        ("scavengr.core", "IMetadataScanner"),
        ("scavengr.config.env_config", "load_env_config"),
        ("scavengr.config.env_config", "get_database_config"),
        ("scavengr.utils", "provide_user_feedback"),
        ("scavengr.utils", "Messages"),
        ("scavengr.utils.constants", "Messages"),
        ("scavengr.utils.constants", "PostgreSQLOIDs"),
    ],
)
def test_nombre_quitado(modulo, nombre):
    assert not hasattr(importlib.import_module(modulo), nombre)


@pytest.mark.parametrize(
    "modulo",
    [
        "scavengr.core.interfaces",
        "scavengr.config.config_manager",
        "scavengr.utils.ui_helpers",
    ],
)
def test_modulo_quitado(modulo):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(modulo)


@pytest.mark.parametrize(
    "clase, metodos",
    [
        (
            "scavengr.infrastructure.database.scanners.MSSQLScanner",
            [
                "get_stored_procedures",
                "get_triggers",
                "get_functions",
                "get_table_statistics",
                "get_columns",
                "get_primary_keys",
                "get_foreign_keys",
            ],
        ),
        (
            "scavengr.infrastructure.database.scanners.MySQLScanner",
            ["get_columns", "get_primary_keys", "get_foreign_keys"],
        ),
        (
            "scavengr.infrastructure.database.scanners.PostgreSQLScanner",
            ["get_columns", "get_primary_keys", "get_foreign_keys"],
        ),
        (
            "scavengr.infrastructure.database.base_scanner.MetadataScanner",
            [
                "get_schema_info",
                "close_cursor",
                "get_columns",
                "get_primary_keys",
                "get_foreign_keys",
            ],
        ),
        (
            "scavengr.config.env_config.EnvConfigManager",
            [
                "get_all_config",
                "get_logging_config",
                "get_security_config",
                "get_advanced_config",
            ],
        ),
        (
            "scavengr.infrastructure.cache.metadata_cache.MetadataCache",
            ["get_cache_info"],
        ),
        ("scavengr.application.dictionary.GenerateDictionary", ["_generate_example"]),
    ],
)
def test_metodos_quitados(clase, metodos):
    modulo, _, nombre = clase.rpartition(".")
    tipo = getattr(importlib.import_module(modulo), nombre)
    assert [m for m in metodos if hasattr(tipo, m)] == []


def test_constantes_sin_uso():
    from scavengr.utils.constants import Commands, DatabaseDefaults

    assert not hasattr(Commands, "INIT")
    assert not hasattr(DatabaseDefaults, "MSSQL_PORT")


def test_lo_que_usa_la_fuente_sigue():
    """Los escáneres y la clase base del conector son internos de la fuente."""
    from scavengr.infrastructure.database import (
        DatabaseConnector,
        MetadataScanner,
        MSSQLScanner,
        MySQLScanner,
        PostgreSQLScanner,
    )
    from scavengr.infrastructure.source.native import ConnectionQueries

    assert issubclass(ConnectionQueries, DatabaseConnector)
    for escaner in (MSSQLScanner, MySQLScanner, PostgreSQLScanner):
        assert issubclass(escaner, MetadataScanner)


def test_drivers_en_la_fuente():
    from scavengr.infrastructure.source.drivers import (
        driver_unavailable,
        require_odbc_driver,
    )

    error = driver_unavailable("postgresql", None)
    assert isinstance(error, E.MissingDependency)
    assert 'pip install "scavengr[postgres]"' in str(error)
    assert callable(require_odbc_driver)


class TestCacheSinPickle:
    def test_pickle_se_rechaza(self, tmp_path):
        with pytest.raises(E.InvalidFormatError, match="json"):
            MetadataCache(cache_dir=str(tmp_path), serialization="pickle")

    def test_json_sin_aviso(self, tmp_path):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            MetadataCache(cache_dir=str(tmp_path))

    def test_un_pkl_viejo_no_se_abre_y_se_puede_borrar(self, tmp_path):
        viejo = tmp_path / ("a" * 32 + ".pkl")
        viejo.write_bytes(b"\x80\x04no se debe abrir")
        cache = MetadataCache(cache_dir=str(tmp_path))
        (entrada,) = cache.list_entries()
        assert entrada["format"] == "pickle (versión anterior)"
        assert cache.clear() == 1
        assert not viejo.exists()

    def test_el_modulo_no_importa_pickle(self):
        import scavengr.infrastructure.cache.metadata_cache as modulo

        assert "pickle" not in vars(modulo)


class TestConfiguracion:
    def test_generation_config_sin_claves_retiradas(self, tmp_path):
        from scavengr.config.env_config import EnvConfigManager

        env = tmp_path / ".env"
        env.write_text(
            "DB_TYPE=postgresql\nSOURCE_SYSTEM_NAME=ERP\nSOURCE_ENVIRONMENT=qa\n",
            encoding="utf-8",
        )
        manager = EnvConfigManager(str(env))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            config = manager.get_generation_config()
        assert config == {
            "source_system": {"name": "ERP"},
            "file_prefix": "diccionario_datos",
        }
        # El .env es contrato de la CLI: la variable retirada se sigue avisando
        assert any("SOURCE_ENVIRONMENT" in a for a in manager.retired_warnings())
