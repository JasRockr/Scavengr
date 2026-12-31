"""Muestreo opcional de valores: patrones de las filas, nunca los valores (D6).

Apagado por defecto. Con ``extract --sample`` o ``sg.scan(sample=...)`` lee hasta
``SampleOptions.rows`` filas de cada tabla con una consulta ``SELECT`` acotada por
``SampleOptions.timeout`` y cuenta, por columna, cuántos valores pasan cada validador
(:mod:`scavengr.sampling.validators`). Cada valor se cuenta y se descarta: ninguno va
a los logs, la caché, el catálogo ni las salidas; el catálogo lleva solo los conteos.

- Solo columnas de texto y numéricas, recortadas a 256 caracteres en la consulta;
  binarias, fechas, booleanas, JSON y XML no se leen.
- La consulta la arma SQLAlchemy con los identificadores citados: nada de SQL
  armado a mano.
- Una tabla que no se puede leer (sin permiso ``SELECT``, fuera de tiempo) se avisa
  con el código ``sample_incomplete``; sus columnas se clasifican solo por el nombre.
  El mensaje del driver no se copia: podría traer valores.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa

from scavengr.catalog import CatalogWarning
from scavengr.core.entities import SampleCounts
from scavengr.sampling.validators import MAX_LARGO, Counts
from scavengr.utils.exceptions import ConfigError

if TYPE_CHECKING:
    from sqlalchemy import Engine

    from scavengr.catalog import Catalog, Column, Table

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())

__all__ = [
    "MAX_ROWS",
    "MAX_TIMEOUT",
    "ColumnSample",
    "SampleOptions",
    "SampleResult",
    "sample_catalog",
]

MAX_ROWS = 10_000
"""Tope de filas por tabla: nadie lee una tabla entera por error."""
MAX_TIMEOUT = 60.0
"""Tope del tiempo límite de cada consulta, en segundos."""

# Tipos que se leen (texto y números) y los que nunca (aunque contengan esas letras)
_LEER = ("char", "text", "string", "int", "numeric", "decimal", "number", "serial")
_NUNCA = (
    "binary",
    "blob",
    "bytea",
    "image",
    "json",
    "xml",
    "geometry",
    "geography",
    "bool",
    "bit",
    "date",
    "time",
    "interval",
    "money",
    "uuid",
    "hierarchyid",
)


@dataclass(frozen=True)
class SampleOptions:
    """Cuántas filas leer de cada tabla y cuánto puede tardar cada consulta.

    Raises:
        ConfigError: Si ``rows`` no está entre 1 y 10 000 o ``timeout`` entre 0,1 y
            60 segundos.
    """

    rows: int = 1000
    timeout: float = 5.0

    def __post_init__(self) -> None:
        if not 1 <= self.rows <= MAX_ROWS:
            raise ConfigError(
                f"El muestreo lee entre 1 y {MAX_ROWS} filas por tabla; se pidió "
                f"{self.rows}"
            )
        if not 0.1 <= self.timeout <= MAX_TIMEOUT:
            raise ConfigError(
                f"El tiempo límite del muestreo va de 0,1 a {MAX_TIMEOUT:g} segundos; "
                f"se pidió {self.timeout:g}"
            )


ColumnSample = SampleCounts
"""Lo que el muestreo vio en una columna: conteos, nunca valores."""


@dataclass
class SampleResult:
    """Los conteos por ``(esquema, tabla, columna)`` y los avisos."""

    samples: dict[tuple[str, str, str], ColumnSample] = field(default_factory=dict)
    warnings: list[CatalogWarning] = field(default_factory=list)


def _se_lee(columna: Column) -> bool:
    tipo = columna.type.lower()
    return any(t in tipo for t in _LEER) and not any(t in tipo for t in _NUNCA)


def _motivo(error: Exception) -> str:
    """Por qué falló una consulta, sin copiar el mensaje del driver."""
    original = getattr(error, "orig", error)
    texto = str(original).lower()
    codigo = str(getattr(original, "pgcode", "") or "")
    if codigo == "42501" or any(
        t in texto
        for t in ("permission denied", "command denied", "permission was denied")
    ):
        return "sin permiso SELECT"
    if codigo == "57014" or any(
        t in texto
        for t in (
            "statement timeout",
            "canceling statement",
            "max_statement_time",
            "max_execution_time",
            "query execution was interrupted",
            "timeout",
        )
    ):
        return "tiempo agotado"
    return f"otro error ({type(original).__name__})"


def _limitar_tiempo(conn: Any, segundos: float) -> Callable[[], None]:
    """Pone el tiempo límite de la consulta según el motor; devuelve cómo quitarlo."""
    motor = conn.dialect.name
    if motor == "postgresql":
        # SET LOCAL vale solo para la transacción del muestreo
        conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(segundos * 1000)}")
        return lambda: None
    if motor in ("mysql", "mariadb"):
        if getattr(conn.dialect, "is_mariadb", False) or motor == "mariadb":
            conn.exec_driver_sql(f"SET SESSION max_statement_time = {segundos:g}")
            return lambda: conn.exec_driver_sql("SET SESSION max_statement_time = 0")
        conn.exec_driver_sql(f"SET SESSION MAX_EXECUTION_TIME = {int(segundos * 1000)}")
        return lambda: conn.exec_driver_sql("SET SESSION MAX_EXECUTION_TIME = 0")
    if motor == "mssql":
        dbapi = conn.connection.dbapi_connection
        anterior = getattr(dbapi, "timeout", 0)
        dbapi.timeout = max(1, math.ceil(segundos))

        def quitar() -> None:
            dbapi.timeout = anterior

        return quitar
    return lambda: None


def _muestrear_tabla(
    engine: Engine, tabla: Table, columnas: list[Column], opciones: SampleOptions
) -> dict[str, Counts]:
    t = sa.table(
        tabla.name,
        *(sa.column(c.name) for c in columnas),
        schema=tabla.schema_name or None,
    )
    consulta = sa.select(
        *(
            sa.cast(t.c[c.name], sa.Unicode(MAX_LARGO)).label(f"c{i}")
            for i, c in enumerate(columnas)
        )
    ).limit(opciones.rows)
    conteos = {c.name: Counts() for c in columnas}
    with engine.connect() as conn, conn.begin():
        quitar = _limitar_tiempo(conn, opciones.timeout)
        try:
            for fila in conn.execution_options(stream_results=True).execute(consulta):
                for columna, valor in zip(columnas, fila, strict=True):
                    conteos[columna.name].add(valor)
        finally:
            quitar()
    return conteos


def sample_catalog(
    engine: Engine,
    catalog: Catalog,
    options: SampleOptions | None = None,
    progress: Callable[[str], None] | None = None,
) -> SampleResult:
    """Muestrea las columnas de texto y numéricas de cada tabla del catálogo.

    Args:
        engine: La conexión (en solo lectura donde el motor lo permite).
        catalog: El catálogo extraído.
        options: Filas y tiempo límite; por defecto, 1000 filas y 5 s.
        progress: Se llama con la tabla en curso.

    Returns:
        SampleResult: Los conteos por columna y el aviso ``sample_incomplete`` con
        las tablas que no se pudieron leer y por qué.
    """
    opciones = options or SampleOptions()
    resultado = SampleResult()
    fallos: dict[str, list[str]] = {}
    for tabla in catalog.tables:
        columnas = [c for c in tabla.columns if _se_lee(c)]
        if not columnas or tabla.kind == "partitioned_table":
            continue
        nombre = f"{tabla.schema_name}.{tabla.name}"
        if progress:
            progress(f"Muestreando {nombre}…")
        try:
            conteos = _muestrear_tabla(engine, tabla, columnas, opciones)
        except Exception as e:  # cualquier fallo de una tabla no corta el muestreo
            motivo = _motivo(e)
            fallos.setdefault(motivo, []).append(nombre)
            # Solo el tipo: el mensaje del driver podría traer valores
            logger.debug("No se pudo muestrear %s: %s", nombre, type(e).__name__)
            continue
        for columna, conteo in conteos.items():
            resultado.samples[(tabla.schema_name, tabla.name, columna)] = ColumnSample(
                rows=conteo.rows, non_null=conteo.non_null, matches=dict(conteo.matches)
            )
    if fallos:
        objetos = sorted(t for tablas in fallos.values() for t in tablas)
        detalle = "; ".join(
            f"{motivo}: {', '.join(sorted(tablas))}"
            for motivo, tablas in fallos.items()
        )
        resultado.warnings.append(
            CatalogWarning(
                code="sample_incomplete",
                message=(
                    f"No se {'pudo' if len(objetos) == 1 else 'pudieron'} muestrear "
                    f"{len(objetos)} {'tabla' if len(objetos) == 1 else 'tablas'} "
                    f"({detalle}). Sus "
                    "columnas se clasificaron solo por el nombre; el muestreo necesita "
                    "permiso SELECT sobre las tablas."
                ),
                objects=objetos,
            )
        )
    return resultado
