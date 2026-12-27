"""El conector solo lee: nunca envía al motor algo que no sea un ``SELECT`` (PR 10f).

``DatabaseConnector.execute_query`` hacía ``commit`` de cualquier consulta que no
empezara por ``SELECT``. Desde el PR 10f solo ejecuta las que empiezan por ``SELECT``
(después de espacios y comentarios) y rechaza lo demás sin llegar al motor. Desde la
0.5.0 (PR 1g) la barrera vive en la clase base: la conexión de la fuente
(``ConnectionQueries``) solo implementa la ejecución.
"""

from typing import Any

import pytest

from scavengr.infrastructure.database.connector import DatabaseConnector
from scavengr.utils.exceptions import ProcessingError


class _Conector(DatabaseConnector):
    def __init__(self) -> None:
        super().__init__()
        self.ejecutadas: list[str] = []

    def _run(self, query: str, params: list[Any] | None) -> Any:
        self.ejecutadas.append(query)
        return [(1,)]


@pytest.mark.parametrize(
    "consulta",
    [
        "SELECT 1",
        "  select 1",
        "-- comentario\nSELECT 1",
        "/* comentario */ SELECT 1",
    ],
)
def test_lee_y_devuelve_las_filas(consulta):
    conector = _Conector()
    assert conector.execute_query(consulta) == [(1,)]
    assert conector.ejecutadas == [consulta]


@pytest.mark.parametrize(
    "consulta",
    [
        "DELETE FROM clientes",
        "UPDATE clientes SET x = 1",
        "INSERT INTO t VALUES (1)",
        "DROP TABLE clientes",
        "TRUNCATE clientes",
        "WITH x AS (SELECT 1) DELETE FROM clientes",
        "EXEC sp_algo",
        "-- SELECT\nDELETE FROM clientes",
        "",
    ],
)
def test_rechaza_lo_que_no_es_una_lectura_sin_ejecutarlo(consulta):
    conector = _Conector()
    with pytest.raises(ProcessingError, match="solo ejecuta consultas de lectura"):
        conector.execute_query(consulta)
    assert conector.ejecutadas == []


def test_la_base_no_se_puede_instanciar():
    with pytest.raises(TypeError):
        DatabaseConnector()  # type: ignore[abstract]
