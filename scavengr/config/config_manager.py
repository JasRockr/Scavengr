"""
Gestor de configuración heredado de la interfaz anterior.

.. deprecated:: 0.0.5
    Usa :class:`scavengr.config.env_config.EnvConfigManager`. Este módulo se quitará
    tras dos versiones menores.

Author: Json Rivera
Date: 2025-09-26
"""

import warnings
from typing import Any, Dict, List, Optional

from scavengr.utils.exceptions import ConfigError

from .env_config import EnvConfigManager

# Claves que acepta validate_connection_config: la normalizada y su nombre antiguo
_REQUIRED = {
    "type": "DB_TYPE",
    "host": "DB_HOST",
    "name": "DB_NAME",
    "user": "DB_USER",
    "password": "DB_PASSWORD",
}


class ConfigManager:
    """
    Envoltorio de :class:`EnvConfigManager` con la interfaz anterior.

    Obsoleto: usa ``EnvConfigManager`` directamente. Los errores de configuración se
    lanzan como :class:`ConfigError`; no se devuelven estructuras vacías.
    """

    def __init__(self, env_file: Optional[str] = None) -> None:
        """
        Inicializa el gestor de configuración.

        Args:
            env_file: Archivo .env específico a cargar (opcional)
        """
        warnings.warn(
            "ConfigManager está obsoleto y se quitará tras dos versiones menores: usa "
            "scavengr.config.env_config.EnvConfigManager.",
            DeprecationWarning,
            stacklevel=2,
        )
        self.env_manager: EnvConfigManager = EnvConfigManager(env_file)
        self.config_data: Dict[str, Any] = {}

    def load_config(self) -> Dict[str, Any]:
        """
        Carga la configuración de la base y de generación.

        Returns:
            Dict[str, Any]: ``{"default": {...}}`` con la configuración combinada.

        Raises:
            ConfigError: Si la configuración falta o es inválida.
        """
        db_config: Dict[str, Any] = self.env_manager.get_db_config()
        generation_config: Dict[str, Any] = self.env_manager.get_generation_config()
        self.config_data = {"default": {**db_config, **generation_config}}
        return self.config_data

    def get_db_config(self, connection_name: str = "default") -> Dict[str, Any]:
        """
        Configuración de la conexión (solo existe ``default``).

        Raises:
            ConfigError: Si la configuración falta o es inválida.
        """
        return self.env_manager.get_db_config()

    def get_available_connections(self) -> List[str]:
        """
        Conexiones disponibles: ``["default"]`` si la configuración es válida.

        Raises:
            ConfigError: Si la configuración falta o es inválida.
        """
        self.env_manager.get_db_config()
        return ["default"]

    def validate_connection_config(self, connection_config: Dict[str, Any]) -> bool:
        """
        Valida que una configuración tenga los campos necesarios.

        Acepta las claves de la configuración normalizada (``type``, ``host``,
        ``name``, ``user``, ``password``) y sus nombres antiguos (``DB_TYPE``…).

        Returns:
            bool: True si es válida.

        Raises:
            ConfigError: Si falta un campo o el tipo de base no está soportado.
        """
        values = {
            key: connection_config.get(key) or connection_config.get(legacy)
            for key, legacy in _REQUIRED.items()
        }
        for key, value in values.items():
            if not value:
                raise ConfigError(f"Configuración inválida: falta el campo '{key}'")
        db_type = str(values["type"]).lower()
        if db_type not in ("postgresql", "mysql", "mssql"):
            raise ConfigError(f"Tipo de base de datos no soportado: {values['type']}")
        return True

    def get_generation_config(self) -> Dict[str, Any]:
        """Configuración de generación del diccionario."""
        return self.env_manager.get_generation_config()
