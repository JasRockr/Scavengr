"""Configuración global de las pruebas."""

import pytest


@pytest.fixture(autouse=True)
def _sin_bienvenida(monkeypatch, tmp_path_factory):
    """Ninguna prueba muestra la bienvenida del primer uso ni escribe su marca en la
    carpeta real del usuario; las pruebas de la bienvenida la vuelven a activar."""
    monkeypatch.setenv("SCAVENGR_NO_WELCOME", "1")
    monkeypatch.setenv("SCAVENGR_CONFIG_DIR", str(tmp_path_factory.mktemp("config")))
