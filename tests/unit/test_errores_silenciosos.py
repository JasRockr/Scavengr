"""[N16][N17] Ningún error se convierte en un resultado vacío sin aviso.

- N16: si un servicio falla al calcular un campo del diccionario, el campo queda vacío
  pero
  el resultado lo avisa, con las columnas afectadas y el error.
- N17: `ConfigManager` y `ConnectionManager` están obsoletos y no se tragan los errores
  de
  configuración.
"""

import json
import os

import pytest

from scavengr import cli
from scavengr.application import GenerateDictionary
from scavengr.application.dictionary import DictionaryResult
from scavengr.utils.exceptions import ConfigError

DBML = """Table ventas.clientes {
  id int [pk]
  email varchar(255)
}

Table ventas.pedidos {
  id int [pk]
  cliente_id int [ref: > ventas.clientes.id]
}
"""

SERVICIOS = [
    ("mask_service", "generate_mask", "MASCARA", "la máscara"),
    (
        "quality_service",
        "generate_criteria",
        "CRITERIOS_CALIDAD",
        "los criterios de calidad",
    ),
    (
        "relationship_analyzer",
        "analyze_relationship",
        "TIPO_RELACION",
        "el tipo de relación",
    ),
]


@pytest.fixture
def dbml(tmp_path):
    path = tmp_path / "e.dbml"
    path.write_text(DBML, encoding="utf-8")
    return path


def _romper(use_case, servicio, metodo, error):
    def falla(*args, **kwargs):
        raise error

    setattr(getattr(use_case, servicio), metodo, falla)


class TestDiccionario:
    """[N16]"""

    def test_resultado_trae_avisos(self):
        assert DictionaryResult(success=True).warnings == []

    def test_sin_fallos_sin_avisos(self, dbml, tmp_path):
        result = GenerateDictionary().execute(
            str(dbml), str(tmp_path / "d.json"), "json"
        )
        assert result.success and result.warnings == []

    @pytest.mark.parametrize("servicio, metodo, campo, nombre", SERVICIOS)
    def test_fallo_de_un_servicio_se_avisa(
        self, dbml, tmp_path, servicio, metodo, campo, nombre
    ):
        use_case = GenerateDictionary()
        _romper(use_case, servicio, metodo, ValueError("dato raro"))
        salida = tmp_path / "d.json"

        result = use_case.execute(str(dbml), str(salida), "json")

        assert result.success
        assert len(result.warnings) == 1, result.warnings
        aviso = result.warnings[0]
        assert nombre in aviso and "4 columnas" in aviso and "dato raro" in aviso
        assert "ventas.clientes.email" in aviso
        filas = json.loads(salida.read_text(encoding="utf-8"))
        assert len(filas) == 4 and all(f[campo] == "" for f in filas)

    def test_errores_distintos_avisos_distintos(self, dbml, tmp_path):
        use_case = GenerateDictionary()
        _romper(use_case, "mask_service", "generate_mask", ValueError("uno"))
        _romper(use_case, "quality_service", "generate_criteria", KeyError("dos"))

        result = use_case.execute(str(dbml), str(tmp_path / "d.json"), "json")

        assert len(result.warnings) == 2

    def test_cli_muestra_el_aviso(self, dbml, tmp_path, capsys, monkeypatch):
        from scavengr.core.services import MaskGeneratorService

        def falla(self, *args, **kwargs):
            raise ValueError("dato raro")

        monkeypatch.setattr(MaskGeneratorService, "generate_mask", falla)
        for var in [k for k in os.environ if k.startswith("DB_")]:
            monkeypatch.delenv(var)
        monkeypatch.chdir(tmp_path)

        codigo = cli.main(
            ["dictionary", "-i", str(dbml), "-o", str(tmp_path / "d.xlsx")]
        )
        salida = capsys.readouterr()

        assert codigo == 0
        assert salida.err.count("Aviso:") == 1 and "la máscara" in salida.err


class TestConfigManagerObsoleto:
    """[N17]"""

    @pytest.fixture
    def sin_config(self, tmp_path, monkeypatch):
        for var in [k for k in os.environ if k.startswith("DB_")]:
            monkeypatch.delenv(var)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("USERPROFILE", str(tmp_path))

    def _manager(self):
        from scavengr.config.config_manager import ConfigManager

        with pytest.warns(DeprecationWarning, match="EnvConfigManager"):
            return ConfigManager()

    def test_obsoleto(self, sin_config):
        self._manager()

    @pytest.mark.parametrize(
        "metodo", ["load_config", "get_db_config", "get_available_connections"]
    )
    def test_sin_configuracion_es_error(self, sin_config, metodo):
        with pytest.raises(ConfigError, match="DB_TYPE"):
            getattr(self._manager(), metodo)()

    def test_valida_las_claves_de_la_configuracion_real(self, sin_config):
        """Antes exigía DB_TYPE/DB_NAME…, que la configuración normalizada no tiene."""
        manager = self._manager()
        normalizada = {
            "type": "postgresql",
            "host": "h",
            "name": "scv",
            "user": "u",
            "password": "p",
        }

        assert manager.validate_connection_config(normalizada) is True
        with pytest.raises(ConfigError, match="name"):
            manager.validate_connection_config({**normalizada, "name": ""})
        with pytest.raises(ConfigError, match="oracle"):
            manager.validate_connection_config({**normalizada, "type": "oracle"})

    def test_connection_manager_obsoleto(self, sin_config):
        from scavengr.infrastructure.database.connector import ConnectionManager

        with pytest.warns(DeprecationWarning, match="create_connector"):
            ConnectionManager()
