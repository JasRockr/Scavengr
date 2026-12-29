"""Límites de tamaño de lo que Scavengr lee.

Un DBML, un catálogo, un ``.env`` o una entrada de la caché pueden venir de alguien
más. Se leen como mucho hasta el límite, sin cargar el archivo entero antes de
comprobarlo: un archivo que no termina nunca (``/dev/zero``, una tubería) tampoco agota
la memoria. Quien pasa a la librería un texto que ya tiene en memoria decide su tamaño.

Los límites dejan mucho margen sobre los esquemas reales y acotan la memoria (medido
el 24 dic 2026: pydbml usa unas 30 veces el tamaño del DBML; el parser propio, unas
19; validar el JSON del catálogo, unas 10):

- DBML, 32 MiB: unas 600 000 columnas con el DBML que escribe Scavengr.
- Catálogo, 64 MiB: unas 500 000 columnas en JSON; también el bloque incrustado del
  DBML al descomprimirse y la caché.
- ``.env``, 1 MiB.
"""

from __future__ import annotations

from typing import BinaryIO

from scavengr.utils.exceptions import InputTooLarge

__all__ = [
    "MAX_CATALOG_BYTES",
    "MAX_DBML_BYTES",
    "MAX_ENV_BYTES",
    "MAX_RULES_BYTES",
    "DBML_HINT",
    "read_bytes",
    "read_dbml",
    "read_text",
]

MiB = 1024 * 1024

MAX_DBML_BYTES = 32 * MiB
"""Tamaño máximo de un DBML que se lee de un archivo."""

MAX_CATALOG_BYTES = 64 * MiB
"""Tamaño máximo de un catálogo en JSON: archivo, bloque incrustado o caché."""

MAX_ENV_BYTES = 1 * MiB
"""Tamaño máximo de un ``.env``."""

MAX_RULES_BYTES = 1 * MiB
"""Tamaño máximo de un archivo de reglas de clasificación (YAML)."""


def _open(path: str) -> BinaryIO:
    return open(path, "rb")


def read_bytes(path: str, *, max_bytes: int, label: str, hint: str = "") -> bytes:
    """Lee un archivo de como mucho ``max_bytes`` bytes.

    Args:
        path: Ruta del archivo.
        max_bytes: El límite.
        label: Qué es, con su artículo, para el mensaje (``"el DBML"``).
        hint: Cómo cambiar el límite, para el final del mensaje.

    Returns:
        bytes: El contenido.

    Raises:
        InputTooLarge: Si pesa más que el límite (se leen como mucho
            ``max_bytes + 1`` bytes para saberlo).
        OSError: Si no se puede abrir; ``FileNotFoundError`` si no existe.
    """
    with _open(path) as handle:
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise InputTooLarge(path, label, max_bytes, hint)
    return data


def read_text(
    path: str, *, max_bytes: int, label: str, encoding: str, hint: str = ""
) -> str:
    """Como :func:`read_bytes`, decodificado y con los fines de línea en ``\\n``,
    como hace ``open()`` en modo texto.

    Raises:
        InputTooLarge: Si pesa más que el límite.
        UnicodeDecodeError: Si no está en ``encoding``.
    """
    raw = read_bytes(path, max_bytes=max_bytes, label=label, hint=hint)
    return raw.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")


DBML_HINT = "Desde Python, read_dbml_file(ruta, max_bytes=...) acepta otro límite."
"""Cómo subir el límite del DBML. La CLI no tiene opción para eso: se agrega si un
esquema real lo necesita."""


def read_dbml(path: str, *, max_bytes: int | None = None, encoding: str) -> str:
    """Lee un DBML con el límite de :data:`MAX_DBML_BYTES` (o ``max_bytes``) y, si
    lo pasa, un error que dice cómo cambiarlo."""
    return read_text(
        path,
        max_bytes=MAX_DBML_BYTES if max_bytes is None else max_bytes,
        label="el DBML",
        encoding=encoding,
        hint=DBML_HINT,
    )
