"""Tests unitarios de las opciones de conexión en config/env_config.py."""

import os

import pytest

from scavengr.config.env_config import ConfigError, EnvConfigManager

BASE = {
    "DB_TYPE": "mssql",
    "DB_HOST": "localhost",
    "DB_NAME": "scv",
    "DB_USER": "lector",
    "DB_PASSWORD": "x",
}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Directorio y home vacíos, sin variables DB_* heredadas; restaura os.environ al
    final."""
    saved = dict(os.environ)
    for key in [k for k in os.environ if k.startswith("DB_")]:
        monkeypatch.delenv(key)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    def configurar(**extra):
        for key, value in {**BASE, **extra}.items():
            monkeypatch.setenv(key, value)
        return EnvConfigManager().get_db_config()

    yield configurar
    os.environ.clear()
    os.environ.update(saved)


class TestCifradoMSSQL:
    """[A6] DB_ENCRYPT y DB_TRUST_SERVER_CERTIFICATE, opcionales."""

    def test_sin_variables_quedan_en_none(self, entorno):
        config = entorno()
        assert config["encrypt"] is None
        assert config["trust_server_certificate"] is None

    @pytest.mark.parametrize(
        "valor, esperado",
        [
            ("yes", "yes"),
            ("true", "yes"),
            ("1", "yes"),
            ("NO", "no"),
            ("false", "no"),
            ("strict", "strict"),
        ],
    )
    def test_encrypt_se_normaliza(self, entorno, valor, esperado):
        assert entorno(DB_ENCRYPT=valor)["encrypt"] == esperado

    @pytest.mark.parametrize(
        "valor, esperado", [("yes", "yes"), ("True", "yes"), ("0", "no")]
    )
    def test_trust_se_normaliza(self, entorno, valor, esperado):
        config = entorno(DB_TRUST_SERVER_CERTIFICATE=valor)
        assert config["trust_server_certificate"] == esperado

    def test_encrypt_invalido_da_error(self, entorno):
        with pytest.raises(ConfigError, match="DB_ENCRYPT"):
            entorno(DB_ENCRYPT="quizas")

    def test_trust_no_acepta_strict(self, entorno):
        with pytest.raises(ConfigError, match="DB_TRUST_SERVER_CERTIFICATE"):
            entorno(DB_TRUST_SERVER_CERTIFICATE="strict")


class TestConfigErrorTipado:
    """ConfigError forma parte de la jerarquía de errores de Scavengr."""

    def test_hereda_de_scavengr_error(self):
        from scavengr.utils.exceptions import ScavengrError

        assert issubclass(ConfigError, ScavengrError)

    def test_misma_clase_en_utils_y_en_config(self):
        """La ruta vieja (config.env_config) y la nueva (utils.exceptions) dan la misma
        clase."""
        from scavengr.utils import exceptions

        assert exceptions.ConfigError is ConfigError
