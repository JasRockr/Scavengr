"""scavengr.infrastructure.cache.metadata_cache
===============================================

Caché opcional de los metadatos extraídos, para no volver a consultar la base en
extracciones repetidas.

- Vive en la carpeta de caché del usuario (``default_cache_dir``), no en el directorio
  de trabajo; ``SCAVENGR_CACHE_DIR`` la cambia.
- Cada entrada se identifica por tipo, host, puerto, base y usuario (nunca la
  contraseña).
- Se guarda en JSON: leer la caché no puede ejecutar código. ``serialization="pickle"``
  sigue disponible pero está obsoleto: cargar un pickle sí puede ejecutar código.
- Las entradas vencen a las 24 horas y se borran solas al guardar otra.
- Solo contiene la estructura de la base (tablas, columnas, restricciones, índices),
  nunca valores de las filas ni contraseñas. En Linux y macOS, la carpeta y los archivos
  son solo del usuario (0700 y 0600).

Examples:
    >>> cache = MetadataCache()  # doctest: +SKIP
    >>> cache.save(db_config, metadata)  # doctest: +SKIP
    >>> cached_data = cache.load(db_config)  # doctest: +SKIP
    >>> cache.clear(expired_only=True)  # doctest: +SKIP

Author: Json Rivera
"""

import hashlib
import json
import logging
import os
import pickle  # nosec B403
import re
import sys
import warnings
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from scavengr.utils import input_limits
from scavengr.utils.exceptions import InputTooLarge, InvalidFormatError
from scavengr.utils.validators import expand_path

logger = logging.getLogger(__name__)

# Versión de la forma de los metadatos guardados. Una entrada con otra versión no se
# usa.
# 2: FK como (constraint, schema, table, column, ref_schema, ref_table, ref_column,
# position).
# 3: PK como (schema, table, column, position) y avisos de visibilidad del escáner.
# 4: clave con puerto y usuario, y datos de la conexión (sin contraseña) en la entrada.
# 5: índices como (schema, table, index, type, is_unique, columns, is_expression) y
#    tipos de columna completos en MySQL y SQL Server.
# 6: objetos que la base tiene y no se extraen ("unextracted"), para avisarlos.
# 7: avisos con código y objetos ("visibility_issues") y la fecha de extracción
#    ("extracted_at"), para armar el catálogo scavengr.catalog/v1 desde la caché.
# 8: el catálogo scavengr.catalog/v1 entero ({"catalog": {...}}), de la fuente con
#    SQLAlchemy Inspector, en lugar de las filas de los escáneres.
CACHE_FORMAT_VERSION = 8

# Nombre de un archivo de la caché: 32 hexadecimales y la extensión del formato
_CACHE_FILE = re.compile(r"^[0-9a-f]{32}\.(json|pkl)$")
_DB_FIELDS = ("type", "host", "port", "name", "user")


def default_cache_dir() -> Path:
    """Carpeta de caché del usuario.

    ``SCAVENGR_CACHE_DIR`` si está definida; si no, la del sistema:
    ``%LOCALAPPDATA%\\Scavengr\\Cache`` en Windows, ``~/Library/Caches/Scavengr`` en
    macOS y ``$XDG_CACHE_HOME/scavengr`` (o ``~/.cache/scavengr``) en Linux.

    Returns:
        Path: La carpeta (no se crea aquí).

    Raises:
        ConfigError: Si ``SCAVENGR_CACHE_DIR`` usa una variable que no está definida.
    """
    configured = os.environ.get("SCAVENGR_CACHE_DIR")
    if configured:
        return Path(expand_path(configured, "SCAVENGR_CACHE_DIR"))
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (
            (Path(base) if base else Path.home() / "AppData" / "Local")
            / "Scavengr"
            / "Cache"
        )
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Scavengr"
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "scavengr"


def _to_json(value: Any) -> Any:
    """Convierte los metadatos a tipos de JSON sin perder su forma.

    Las filas que devuelven los drivers (tuplas, ``pyodbc.Row``) pasan a listas,
    ``Decimal`` a número y las fechas a ISO 8601. Un tipo desconocido es un error: nunca
    se guarda su texto, porque al leerlo ya no sería el mismo dato.

    Raises:
        TypeError: Si encuentra un valor que no sabe convertir.
    """
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _to_json(item) for key, item in value.items()}
    if isinstance(value, (bytes, bytearray)):
        raise TypeError("la caché no guarda valores binarios")
    try:
        items = iter(value)
    except TypeError:
        raise TypeError(
            f"la caché no sabe guardar valores de tipo {type(value).__name__}"
        ) from None
    return [_to_json(item) for item in items]


def _db_summary(db_config: dict[str, Any]) -> dict[str, Any]:
    """Datos de la conexión que identifican la entrada (sin contraseña)."""
    return {field: db_config.get(field) for field in _DB_FIELDS}


class MetadataCache:
    """Guarda, carga y limpia la caché de metadatos.

    Args:
        cache_dir: Carpeta de la caché. Por defecto, ``default_cache_dir()``.
        ttl_hours: Horas de validez de una entrada. Default: 24.
        serialization: ``"json"`` (por defecto) u ``"pickle"`` (obsoleto).

    Attributes:
        cache_dir (Path): Carpeta de la caché.
        ttl (timedelta): Tiempo de vida de una entrada.
        serialization (str): Formato usado.
    """

    def __init__(
        self,
        cache_dir: str | None = None,
        ttl_hours: int = 24,
        serialization: str = "json",
    ) -> None:
        """Inicializa la caché y crea su carpeta si no existe.

        Raises:
            InvalidFormatError: Si serialization no es "json" ni "pickle".
        """
        if serialization not in ("pickle", "json"):
            raise InvalidFormatError(serialization, ["json", "pickle"])
        if serialization == "pickle":
            warnings.warn(
                "serialization='pickle' está obsoleto: cargar un pickle puede ejecutar "
                "código. Usa el formato por defecto, JSON.",
                DeprecationWarning,
                stacklevel=2,
            )

        self.cache_dir = (
            Path(cache_dir) if cache_dir is not None else default_cache_dir()
        )
        self.ttl = timedelta(hours=ttl_hours)
        self.serialization = serialization

        self.cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            os.chmod(self.cache_dir, 0o700)
        logger.debug(f"Directorio de cache: {self.cache_dir.absolute()}")

    # ------------------------------------------------------------------ claves y rutas

    def _generate_cache_key(self, db_config: dict[str, Any]) -> str:
        """Clave de la entrada: tipo, host, puerto, base y usuario (M3).

        La contraseña no entra en la clave. El MD5 solo da un nombre de archivo
        estable; no protege nada.

        Returns:
            str: 32 caracteres hexadecimales.
        """
        key_str = "|".join(
            "" if db_config.get(field) is None else str(db_config.get(field))
            for field in _DB_FIELDS
        )
        # MD5 solo como nombre de archivo, no como medida de seguridad
        hash_obj = hashlib.md5(key_str.encode("utf-8"), usedforsecurity=False)  # nosec B324
        return hash_obj.hexdigest()

    def _get_cache_path(self, cache_key: str) -> Path:
        """Ruta del archivo de una entrada."""
        extension = "pkl" if self.serialization == "pickle" else "json"
        return self.cache_dir / f"{cache_key}.{extension}"

    def _cache_files(self) -> list[Path]:
        """Archivos de la caché en la carpeta; ignora cualquier otro archivo."""
        if not self.cache_dir.is_dir():
            return []
        return sorted(
            path
            for path in self.cache_dir.iterdir()
            if path.is_file() and _CACHE_FILE.match(path.name)
        )

    def _read(self, path: Path) -> dict[str, Any]:
        """Lee una entrada en el formato que indica su extensión."""
        if path.suffix == ".pkl":
            # Solo en modo pickle (obsoleto) y solo archivos que generó la propia caché
            with open(path, "rb") as f:
                data: dict[str, Any] = pickle.load(f)  # nosec B301
            return data
        loaded: dict[str, Any] = json.loads(
            input_limits.read_bytes(
                str(path),
                max_bytes=input_limits.MAX_CATALOG_BYTES,
                label="la entrada de la caché",
            )
        )
        return loaded

    def _age(self, data: dict[str, Any]) -> timedelta:
        return datetime.now() - datetime.fromisoformat(data["timestamp"])

    # ------------------------------------------------------------------ guardar y
    # cargar

    def save(
        self, db_config: dict[str, Any], metadata: dict[str, Any], prune: bool = True
    ) -> bool:
        """Guarda los metadatos de una base.

        Args:
            db_config: Configuración de la conexión (solo se guardan tipo, host,
                puerto, base y usuario).
            metadata: Metadatos a guardar.
            prune: Si True (por defecto), borra antes las entradas vencidas o de otra
                versión de formato.

        Returns:
            bool: True si se guardó.
        """
        try:
            if prune:
                self.prune()
            cache_path = self._get_cache_path(self._generate_cache_key(db_config))
            cache_data = {
                "format_version": CACHE_FORMAT_VERSION,
                "timestamp": datetime.now().isoformat(),
                "db_config": _db_summary(db_config),
                "metadata": metadata,
            }
            if self.serialization == "pickle":
                with open(cache_path, "wb") as f:
                    pickle.dump(cache_data, f, protocol=pickle.HIGHEST_PROTOCOL)
            else:
                # Se convierte antes de abrir el archivo: si falla, no queda a medias
                content = json.dumps(_to_json(cache_data), ensure_ascii=False)
                if len(content.encode("utf-8")) > input_limits.MAX_CATALOG_BYTES:
                    # Una entrada que load() no leería: mejor no escribirla
                    raise InputTooLarge(
                        str(cache_path),
                        "la entrada de la caché",
                        input_limits.MAX_CATALOG_BYTES,
                    )
                with open(cache_path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(content)
            if os.name == "posix":
                os.chmod(cache_path, 0o600)
            logger.info(f"Metadatos guardados en la caché: {cache_path.name}")
            return True
        except Exception as e:
            logger.warning(f"No se pudo guardar la caché: {str(e)}")
            return False

    def load(
        self, db_config: dict[str, Any], force_refresh: bool = False
    ) -> dict[str, Any] | None:
        """Carga los metadatos de una base si hay una entrada vigente.

        Args:
            db_config: Configuración de la conexión.
            force_refresh: Si True, no usa la caché.

        Returns:
            Los metadatos, o None si no hay entrada vigente.
        """
        if force_refresh:
            logger.info("Force refresh activado, ignorando cache")
            return None

        cache_path = self._get_cache_path(self._generate_cache_key(db_config))
        if not cache_path.exists():
            logger.debug(f"No existe cache: {cache_path.name}")
            return None
        try:
            cache_data = self._read(cache_path)
            if cache_data.get("format_version") != CACHE_FORMAT_VERSION:
                logger.info(
                    f"Cache de otra versión de Scavengr ignorado: {cache_path.name}"
                )
                return None
            if self._age(cache_data) >= self.ttl:
                logger.info(f"Cache vencido: {cache_path.name}")
                return None
            logger.info(f"Cache válido cargado: {cache_path.name}")
            metadata: dict[str, Any] = cache_data["metadata"]
            return metadata
        except Exception as e:
            logger.warning(f"Error cargando cache: {str(e)}")
            return None

    # ------------------------------------------------------------------ inspeccionar y
    # limpiar

    def list_entries(self) -> list[dict[str, Any]]:
        """Describe cada entrada de la caché.

        Los archivos pickle de una versión anterior no se abren (podrían ejecutar
        código): se listan como formato anterior, con la fecha del archivo.

        Returns:
            Una entrada por archivo: ``path``, ``db`` (tipo, host, puerto, base y
            usuario, o None), ``timestamp``, ``age_hours``, ``is_valid`` y
            ``size_bytes``.
        """
        entries = []
        for path in self._cache_files():
            entry: dict[str, Any] = {
                "path": str(path),
                "db": None,
                "size_bytes": path.stat().st_size,
                "is_valid": False,
            }
            try:
                if path.suffix == ".pkl" and self.serialization != "pickle":
                    timestamp = datetime.fromtimestamp(path.stat().st_mtime)
                    entry["format"] = "pickle (versión anterior)"
                else:
                    data = self._read(path)
                    timestamp = datetime.fromisoformat(data["timestamp"])
                    entry["db"] = data.get("db_config")
                    entry["is_valid"] = (
                        data.get("format_version") == CACHE_FORMAT_VERSION
                        and datetime.now() - timestamp < self.ttl
                    )
                    entry["format"] = path.suffix[1:]
                entry["timestamp"] = timestamp.isoformat()
                entry["age_hours"] = (datetime.now() - timestamp).total_seconds() / 3600
            except Exception as e:
                logger.debug(f"Entrada ilegible {path.name}: {e}")
                entry["timestamp"] = None
                entry["age_hours"] = None
            entries.append(entry)
        return entries

    def prune(self) -> int:
        """Borra las entradas de este formato que vencieron o son de otra versión.

        Returns:
            int: Número de archivos borrados.
        """
        extension = ".pkl" if self.serialization == "pickle" else ".json"
        deleted = 0
        for entry in self.list_entries():
            path = Path(entry["path"])
            if path.suffix == extension and not entry["is_valid"]:
                path.unlink(missing_ok=True)
                deleted += 1
        if deleted:
            logger.info(f"{deleted} entrada(s) vencida(s) borrada(s) de la caché")
        return deleted

    def clear(
        self, db_config: dict[str, Any] | None = None, expired_only: bool = False
    ) -> int:
        """Borra entradas de la caché. Solo toca archivos de la caché.

        Args:
            db_config: Si se da, borra solo la entrada de esa base.
            expired_only: Si True, borra solo las entradas que ya no sirven (vencidas,
                de otra versión o de un formato anterior).

        Returns:
            int: Número de archivos borrados.
        """
        if db_config is not None:
            path = self._get_cache_path(self._generate_cache_key(db_config))
            if path.exists():
                path.unlink()
                return 1
            return 0

        deleted = 0
        for entry in self.list_entries():
            if expired_only and entry["is_valid"]:
                continue
            Path(entry["path"]).unlink(missing_ok=True)
            deleted += 1
        logger.info(f"{deleted} archivo(s) de cache eliminados")
        return deleted

    def get_cache_info(self, db_config: dict[str, Any]) -> dict[str, Any] | None:
        """Información de la entrada de una base, o None si no existe."""
        cache_path = self._get_cache_path(self._generate_cache_key(db_config))
        for entry in self.list_entries():
            if entry["path"] == str(cache_path) and entry["timestamp"] is not None:
                return {
                    "path": entry["path"],
                    "timestamp": entry["timestamp"],
                    "age_hours": entry["age_hours"],
                    "is_valid": entry["is_valid"],
                    "size_bytes": entry["size_bytes"],
                    "serialization": self.serialization,
                }
        return None
