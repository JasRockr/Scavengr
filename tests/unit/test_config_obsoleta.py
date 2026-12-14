"""Getters de configuración con valores inventados: obsoletos (PR 10f).

``get_security_config()`` devolvía ``connection_timeout: 30`` y ``max_retries: 3``,
pero nada los aplica: ninguna conexión usa ese tiempo de espera ni reintenta. Lo mismo
con ``get_logging_config()`` y ``get_advanced_config()``. Quien los leyera creería
que hay una configuración que no existe. Siguen devolviendo lo mismo, con un
``DeprecationWarning``, y se quitan tras dos versiones menores. ``get_all_config()``
los incluye, así que también es obsoleto.
"""

import pytest

from scavengr.config.env_config import EnvConfigManager

ENV = (
    "DB_TYPE=postgresql\nDB_HOST=h\nDB_NAME=n\nDB_USER=u\nDB_PASSWORD=una-clave-larga\n"
)


@pytest.fixture
def manager(tmp_path):
    archivo = tmp_path / "x.env"
    archivo.write_text(ENV, encoding="utf-8")
    return EnvConfigManager(str(archivo))


@pytest.mark.parametrize(
    "metodo, esperado",
    [
        ("get_logging_config", {"level": "INFO", "debug_mode": False}),
        ("get_security_config", {"connection_timeout": 30, "max_retries": 3}),
        ("get_advanced_config", {}),
    ],
)
def test_avisan_que_nada_los_aplica(manager, metodo, esperado):
    with pytest.warns(DeprecationWarning, match="nada los aplica"):
        assert getattr(manager, metodo)() == esperado


def test_get_all_config_tambien(manager):
    with pytest.warns(DeprecationWarning, match="get_all_config"):
        config = manager.get_all_config()
    assert set(config) == {"database", "generation", "logging", "security", "advanced"}
