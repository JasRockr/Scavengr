"""scavengr.infrastructure.database.connector
=============================================

La conexión sobre la que corren las consultas de los escáneres (interno).

Desde la 0.5.0 la extracción usa la fuente de SQLAlchemy (``sg.scan``); los
conectores por motor de la 0.0.5 se quitaron (PR 1g). Queda la base que reciben los
escáneres, con la barrera que comparten todas las consultas: solo ``SELECT``.

Author: Json Rivera
"""

import re
from abc import ABC, abstractmethod
from typing import Any

from scavengr.utils.exceptions import ProcessingError

__all__ = ["DatabaseConnector", "is_read_query"]

# Espacios y comentarios SQL al inicio de una consulta
_LEADING = re.compile(r"\A(?:\s+|--[^\n]*(?:\n|\Z)|/\*.*?\*/)*", re.S)


def is_read_query(query: str) -> bool:
    """True si la consulta empieza por ``SELECT``, sin contar espacios ni
    comentarios."""
    return re.match(r"SELECT\b", _LEADING.sub("", query, count=1), re.I) is not None


class DatabaseConnector(ABC):
    """Una conexión que solo ejecuta consultas de lectura.

    Las subclases implementan :meth:`_run`; :meth:`execute_query` rechaza antes
    cualquier consulta que no empiece por ``SELECT``, sin que llegue al motor.
    """

    def __init__(self) -> None:
        self.connection: Any | None = None

    def execute_query(self, query: str, params: list[Any] | None = None) -> Any:
        """Ejecuta una consulta de lectura y devuelve sus filas.

        Args:
            query: Consulta SQL de lectura.
            params: Parámetros para la consulta (opcional).

        Returns:
            Las filas del resultado.

        Raises:
            ProcessingError: Si la consulta no es de lectura, o si el motor la rechaza.
        """
        if not is_read_query(query):
            first = query.strip().split(None, 1)[0] if query.strip() else "(vacía)"
            raise ProcessingError(
                "la consulta",
                f"Scavengr solo ejecuta consultas de lectura (SELECT); no se ejecutó "
                f"una que empieza por {first[:20]!r}",
            )
        return self._run(query, params)

    @abstractmethod
    def _run(self, query: str, params: list[Any] | None) -> Any:
        """Ejecuta una consulta ya revisada."""
