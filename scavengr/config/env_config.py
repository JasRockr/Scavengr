"""
Configuración de la conexión y de las salidas.

Combina las variables del proceso con los archivos ``.env`` (``.env.local``, ``.env`` y
``~/.scavengr.env``, o solo el de ``--env-file``) sin escribir en ``os.environ``. El
orden de precedencia está en ``EnvConfigManager``.

Author: Json Rivera
"""

import io
import logging
import os
import warnings
from typing import Any

from dotenv import dotenv_values

from scavengr.utils import input_limits

# ConfigError vive en utils.exceptions; se reexporta aquí para no romper la ruta de
# import vieja
from scavengr.utils.exceptions import ConfigError, InputTooLarge

logger = logging.getLogger(__name__)


# Se leían, pero ninguna salida las usó nunca: si están definidas, se avisa que no
# tienen
# efecto. get_generation_config() sigue devolviendo sus claves por compatibilidad.
RETIRED_VARIABLES = ("SOURCE_SYSTEM_VERSION", "SOURCE_ENVIRONMENT")

_YES = ("yes", "true", "1", "on")
_NO = ("no", "false", "0", "off")


def _odbc_flag(
    env_var: str, value: str | None, extra: tuple[str, ...] = ()
) -> str | None:
    """Normaliza una opción sí/no de ODBC; `None` si no se configuró.

    Raises:
        ConfigError: Si el valor no es uno de los aceptados.
    """
    if value is None or value.strip() == "":
        return None
    normalized = value.strip().lower()
    if normalized in _YES:
        return "yes"
    if normalized in _NO:
        return "no"
    if normalized in extra:
        return normalized
    allowed = ", ".join(("yes", "no") + extra)
    raise ConfigError(
        f"Valor inválido para {env_var}: '{value}'. Valores aceptados: {allowed}."
    )


def _read_env_file(path: str) -> dict[str, str]:
    """Lee un archivo .env sin tocar ``os.environ``; las claves sin valor se ignoran.

    Acepta UTF-8 (con o sin BOM) y UTF-16 con BOM, que es lo que escribe
    ``echo X > .env`` en Windows PowerShell 5.1.

    Raises:
        ConfigError: Si el archivo no está en ninguna de esas codificaciones o pesa
            más de ``input_limits.MAX_ENV_BYTES`` (1 MiB).
    """
    try:
        raw = input_limits.read_bytes(
            path, max_bytes=input_limits.MAX_ENV_BYTES, label="el archivo .env"
        )
    except InputTooLarge as e:
        raise ConfigError(str(e)) from e
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        raise ConfigError(
            f"No se pudo leer {path}: guárdalo en UTF-8 (o UTF-16 con BOM)."
        ) from None
    values = dotenv_values(stream=io.StringIO(text))
    return {k: v for k, v in values.items() if v is not None}


class EnvConfigManager:
    """Lee la configuración de las variables del proceso y de los archivos ``.env``.

    La precedencia y los archivos que se leen están en ``__init__``; ``loaded_files``
    dice cuáles se cargaron.
    """

    def __init__(self, env_file: str | None = None):
        """
        Inicializar el gestor de configuración.

        Con ``env_file`` solo se leen ese archivo y las variables del proceso, y el
        archivo gana. Sin él, la precedencia es: variables del proceso > ``.env.local``
        >
        ``.env`` (los dos en el directorio actual) > ``~/.scavengr.env``. Los niveles se
        combinan por variable.

        Los archivos se leen sin escribir en ``os.environ``.

        Args:
            env_file: Archivo .env específico a cargar (opcional)

        Raises:
            ConfigError: Si ``env_file`` no existe.
        """
        self.loaded_files: list[str] = []
        self._values: dict[str, str] = self._load_environment(env_file)

    def _load_environment(self, env_file: str | None = None) -> dict[str, str]:
        """Combina las variables del proceso y los archivos .env según la
        precedencia."""
        process = dict(os.environ)

        if env_file:
            if not os.path.isfile(env_file):
                raise ConfigError(f"No existe el archivo de configuración: {env_file}")
            self.loaded_files = [env_file]
            logger.debug("Archivo .env cargado (exclusivo): %s", env_file)
            return {**process, **_read_env_file(env_file)}

        current_dir: str = os.getcwd()
        home_dir: str = os.path.expanduser("~")
        candidates = [
            os.path.join(current_dir, ".env.local"),  # Específico del desarrollador
            os.path.join(current_dir, ".env"),  # Del proyecto
            os.path.join(home_dir, ".scavengr.env"),  # Global del usuario
        ]

        values: dict[str, str] = {}
        # Del nivel más bajo al más alto, para que cada uno pise al anterior
        for path in reversed(candidates):
            if os.path.isfile(path):
                values.update(_read_env_file(path))
                self.loaded_files.insert(0, path)
                logger.debug("Archivo .env cargado: %s", path)
        values.update(process)
        return values

    def _get(self, env_var: str, default: Any = None) -> Any:
        """Lee una variable de la configuración combinada."""
        return self._values.get(env_var, default)

    def _validate_env_var(
        self, env_var: str, default: Any = None, required: bool = False
    ) -> Any:
        """
        Validar una variable de entorno.

        Args:
            env_var (str): Nombre de la variable de entorno.
            default (Any): Valor por defecto si no está configurada.
            required (bool): Indica si la variable es obligatoria.

        Returns:
            Any: Valor de la variable de entorno.

        Raises:
            ConfigError: Si la variable requerida no está configurada.
        """
        value = self._get(env_var, default)
        if required and not value and value != "":
            raise ConfigError(
                f"La variable de entorno requerida '{env_var}' no está configurada."
            )
        return value

    def get_db_config(self, env_prefix: str = "DB") -> dict[str, Any]:
        """
        Obtener configuración de base de datos desde variables de entorno.

        Args:
            env_prefix: Prefijo para las variables (DB, PROD_DB, DEV_DB, etc.)

        Returns:
            Dict con configuración de base de datos
        """
        prefix: str = f"{env_prefix}_" if not env_prefix.endswith("_") else env_prefix

        # Variables requeridas
        required_vars: dict[str, str] = {
            "type": f"{prefix}TYPE",
            "host": f"{prefix}HOST",
            "name": f"{prefix}NAME",
            "user": f"{prefix}USER",
            "password": f"{prefix}PASSWORD",
        }

        # Variables opcionales con valores por defecto
        optional_vars: dict[str, tuple[str, Any | None]] = {
            "port": (f"{prefix}PORT", None),
            "driver": (f"{prefix}DRIVER", None),
            "encrypt": (f"{prefix}ENCRYPT", None),
            "trust_server_certificate": (f"{prefix}TRUST_SERVER_CERTIFICATE", None),
        }

        config: dict[str, Any] = {}

        # Validar y cargar variables requeridas
        for key, env_var in required_vars.items():
            config[key] = self._validate_env_var(env_var, required=True)

        # Validar el tipo de base de datos
        supported_db_types = ["postgresql", "mysql", "mssql"]
        if config["type"].lower() not in supported_db_types:
            raise ConfigError(
                f"Tipo de base de datos no soportado: {config['type']}. Tipos "
                f"soportados: {', '.join(supported_db_types)}"
            )

        # Cargar variables opcionales con nombres simples
        for key, (env_var, default) in optional_vars.items():
            config[key] = self._validate_env_var(env_var, default=default)

        # Puerto: entero o error. Cambiarlo en silencio por el de por defecto puede
        # llevar a otra base que escuche ahí.
        if config["port"] not in (None, ""):
            try:
                config["port"] = int(config["port"])
            except ValueError:
                raise ConfigError(
                    f"Valor inválido para {prefix}PORT: '{config['port']}'. Debe ser "
                    "un número."
                ) from None
        else:
            config["port"] = None

        # Cifrado de SQL Server: se normaliza a los valores que entiende ODBC
        config["encrypt"] = _odbc_flag(
            f"{prefix}ENCRYPT", config["encrypt"], extra=("strict",)
        )
        config["trust_server_certificate"] = _odbc_flag(
            f"{prefix}TRUST_SERVER_CERTIFICATE", config["trust_server_certificate"]
        )

        return config

    def retired_warnings(self) -> list[str]:
        """Un aviso por cada variable retirada que esté definida (ver
        ``RETIRED_VARIABLES``)."""
        return [
            f"{variable} no tiene efecto: ninguna salida de Scavengr la usa y se "
            "retirará. Puedes quitarla de tu configuración."
            for variable in RETIRED_VARIABLES
            if variable in self._values
        ]

    def get_generation_config(self) -> dict[str, Any]:
        """Obtener configuración para generación de diccionarios.

        ``source_system.version`` y ``source_system.environment`` siguen por
        compatibilidad, pero ninguna salida los usa: si sus variables están definidas,
        emite un ``DeprecationWarning``.
        """
        defined = [v for v in RETIRED_VARIABLES if v in self._values]
        if defined:
            warnings.warn(
                f"{', '.join(defined)} no tiene efecto y se retirará; "
                "source_system.version y source_system.environment también.",
                DeprecationWarning,
                stacklevel=2,
            )
        return {
            "source_system": {
                "name": self._get("SOURCE_SYSTEM_NAME", "Sistema de Base de Datos"),
                "version": self._get("SOURCE_SYSTEM_VERSION", "1.0"),
                "environment": self._get("SOURCE_ENVIRONMENT", "production"),
            },
            "file_prefix": self._get("OUTPUT_FILE_PREFIX", "diccionario_datos"),
        }

    def _fixed_values(self, method: str, values: dict[str, Any]) -> dict[str, Any]:
        """Valores fijos de un getter obsoleto, con su DeprecationWarning."""
        warnings.warn(
            f"{method}() está obsoleto: devuelve valores fijos que nada los aplica "
            "(ninguna conexión usa ese tiempo de espera ni reintenta) y se quitará "
            "tras dos versiones menores.",
            DeprecationWarning,
            stacklevel=3,
        )
        return values

    def get_logging_config(self) -> dict[str, Any]:
        """Obsoleto: valores fijos que nada aplica. Se quitará tras dos versiones
        menores."""
        return self._fixed_values(
            "get_logging_config", {"level": "INFO", "debug_mode": False}
        )

    def get_security_config(self) -> dict[str, Any]:
        """Obsoleto: ``connection_timeout`` y ``max_retries`` son valores fijos que
        ninguna conexión aplica. Se quitará tras dos versiones menores."""
        return self._fixed_values(
            "get_security_config", {"connection_timeout": 30, "max_retries": 3}
        )

    def get_advanced_config(self) -> dict[str, Any]:
        """Obsoleto: devuelve un diccionario vacío. Se quitará tras dos versiones
        menores."""
        return self._fixed_values("get_advanced_config", {})

    def get_all_config(self) -> dict[str, Any]:
        """Obsoleto: junta la configuración con los getters de valores fijos. Usa
        ``get_db_config()`` y ``get_generation_config()``. Se quitará tras dos
        versiones menores."""
        warnings.warn(
            "get_all_config() está obsoleto: incluye valores fijos que nada los "
            "aplica; "
            "usa get_db_config() y get_generation_config().",
            DeprecationWarning,
            stacklevel=2,
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            return {
                "database": self.get_db_config(),
                "generation": self.get_generation_config(),
                "logging": self.get_logging_config(),
                "security": self.get_security_config(),
                "advanced": self.get_advanced_config(),
            }

    def validate_config(self) -> dict[str, Any]:
        """
        Validar configuración esencial.

        Returns:
            Dict con resultado de validación
        """
        issues: list[str] = []
        warnings: list[str] = []

        try:
            db_config: dict[str, Any] = self.get_db_config()

            # Contraseñas inseguras comunes
            non_secured_pass: list[str] = ["", "password", "123456", "admin", "root"]

            #  == 'test_password' or db_config['password'] == ""
            # Validar configuración de BD
            if db_config["password"] in non_secured_pass:
                warnings.append(
                    "La contraseña parece de prueba o está vacía; en producción usa "
                    "una segura."
                )

        except ConfigError as e:
            issues.append(str(e))

        return {"valid": len(issues) == 0, "issues": issues, "warnings": warnings}


# Funciones de utilidad para compatibilidad
def load_env_config(env_file: str | None = None) -> EnvConfigManager:
    """
    Función de utilidad para crear gestor de configuración.

    Args:
        env_file: Archivo .env específico (opcional)

    Returns:
        EnvConfigManager configurado
    """
    return EnvConfigManager(env_file)


def get_database_config(env_prefix: str = "DB") -> dict[str, Any]:
    """
    Función rápida para obtener configuración de BD.

    Args:
        env_prefix: Prefijo de variables (DB, PROD_DB, DEV_DB)

    Returns:
        Dict con configuración de base de datos
    """
    manager = EnvConfigManager()
    return manager.get_db_config(env_prefix)
