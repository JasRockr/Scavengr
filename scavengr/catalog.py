"""El catálogo ``scavengr.catalog/v2``: el modelo canónico de los metadatos.

Es el formato público de Scavengr: lo que produce la extracción y lo que consumen el
diccionario, el informe, la exportación a DBML y las integraciones. Las claves van en
inglés (es un contrato para otros programas) y los mensajes, en español.

Reglas del contrato:

- Cada tabla se identifica por ``(schema, name)`` y lleva anidadas sus columnas, su PK,
  sus FK, sus restricciones UNIQUE y sus índices. Las columnas de una PK, una FK, una
  UNIQUE o un índice van en el orden de la restricción.
- Los campos vacíos se escriben como ``null``: la forma del JSON es siempre la misma.
- ``unextracted`` y ``warnings`` llevan códigos estables (``view``,
  ``hidden_defaults``…) además del mensaje, para que un programa no tenga que
  interpretar frases.
- Nunca lleva host, puerto, usuario, contraseña ni valores de las filas.
- ``scavengr.catalog/v2`` es extensible: acepta y conserva las claves que no conoce, así
  que crece con campos opcionales y códigos nuevos sin cambiar de versión, y un lector
  de hoy puede leer un catálogo de mañana. Renombrar, quitar o cambiar el tipo de un
  campo exige ``scavengr.catalog/v3``.
- Scavengr sigue leyendo ``scavengr.catalog/v1`` (la 0.5): v2 lo contiene, así que se
  lee tal cual y se escribe como v2. La diferencia es ``Column.classification`` y que
  v1 rechazaba las claves desconocidas.

El JSON Schema publicado está en :data:`JSON_SCHEMA_URL`.

Examples:
    >>> catalogo = parse_catalog(
    ...     '{"schema_version": "scavengr.catalog/v2",'
    ...     ' "generator": {"name": "scavengr", "version": "0.5.0"},'
    ...     ' "source": {"engine": "postgresql", "database": "scv",'
    ...     ' "server_version": null},'
    ...     ' "extracted_at": "2026-12-21T19:41:47Z", "tables": [],'
    ...     ' "unextracted": [], "warnings": []}'
    ... )
    >>> catalogo.source.engine
    'postgresql'
"""

from __future__ import annotations

import builtins
from datetime import UTC, datetime
from typing import Any, Final, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    ValidationError,
    field_validator,
    model_validator,
)

from scavengr.utils import input_limits
from scavengr.utils.exceptions import FileNotFoundError, InvalidCatalog

__all__ = [
    "FORBIDDEN_KEYS",
    "FORBIDDEN_PARTS",
    "JSON_SCHEMA_URL",
    "READABLE_VERSIONS",
    "SCHEMA_VERSION",
    "UNEXTRACTED_KINDS",
    "Catalog",
    "CatalogWarning",
    "Column",
    "ColumnClassification",
    "SampleEvidence",
    "ForeignKey",
    "Generator",
    "Index",
    "IndexElement",
    "InvalidCatalog",
    "PrimaryKey",
    "Source",
    "Table",
    "TableStats",
    "UniqueConstraint",
    "Unextracted",
    "json_schema",
    "parse_catalog",
    "read_catalog_file",
]

SCHEMA_VERSION: Final = "scavengr.catalog/v2"
"""La versión que escribe Scavengr."""
READABLE_VERSIONS: Final = ("scavengr.catalog/v1", SCHEMA_VERSION)
"""Las versiones que lee: v1 (de la 0.5) se lee como v2, que la contiene."""
JSON_SCHEMA_URL = "https://scavengr.jsonrivera.dev/schemas/catalog/v2.json"

# Etiqueta que usan los escáneres (y la consola) → código estable del catálogo
UNEXTRACTED_KINDS = {
    "tabla particionada": "partitioned_table",
    "tabla foránea": "foreign_table",
    "tabla sin columnas": "empty_table",
    "vista": "view",
    "vista materializada": "materialized_view",
    "comentario": "comment",
    "función": "function",
    "procedimiento": "procedure",
    "trigger": "trigger",
}

UnextractedKind = Literal[
    "partitioned_table",
    "foreign_table",
    "empty_table",
    "view",
    "materialized_view",
    "comment",
    "function",
    "procedure",
    "trigger",
    "other",
]

WarningCode = Literal[
    "no_tables",
    "no_primary_keys",
    "hidden_defaults",
    "limited_visibility",
    "unextracted",
    "fk_outside_catalog",
    # Reservado: sin permiso para ver las estadísticas de filas y tamaño (Fase 2)
    "hidden_statistics",
    # Leído de un DBML: qué no trae (motor, base, fecha) o qué no se pudo representar
    "from_dbml",
    # Con --sample: tablas que no se pudieron muestrear (permiso SELECT, tiempo)
    "sample_incomplete",
]


# Claves que el catálogo nunca lleva, ni siquiera como extensión: los datos de la
# conexión y las credenciales, y lo que contendría valores de las filas. Se comparan
# en minúsculas y sin ``_`` ni ``-``: las de FORBIDDEN_KEYS, enteras (``Host``); las de
# FORBIDDEN_PARTS, también dentro de otra (``DB-Password``, ``client_secret``).
FORBIDDEN_KEYS: Final = frozenset(
    {"host", "hostname", "port", "user", "username", "usuario", "pwd", "dsn"}
    | {"sample", "samples", "muestra", "muestras"}
)
FORBIDDEN_PARTS: Final = frozenset(
    {"password", "passwd", "contrasena", "secret", "token", "apikey"}
    | {"connectionstring", "odbcconnect", "samplevalue", "examplevalue"}
)
# Para el JSON Schema publicado: los nombres exactos más comunes (un validador sin
# Python no puede normalizar)
_SCHEMA_FORBIDDEN: list[JsonValue] = [*sorted(FORBIDDEN_KEYS | FORBIDDEN_PARTS)]


def _normal(key: str) -> str:
    return key.lower().replace("_", "").replace("-", "")


def _is_forbidden(key: str) -> bool:
    normal = _normal(key)
    return normal in FORBIDDEN_KEYS or any(p in normal for p in FORBIDDEN_PARTS)


def _forbidden_in(value: Any, path: str) -> str | None:
    """La ruta de la primera clave prohibida dentro de ``value``, o ``None``."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if isinstance(key, str) and _is_forbidden(key):
                return f"{path}.{key}" if path else key
            found = _forbidden_in(inner, f"{path}.{key}" if path else str(key))
            if found:
                return found
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            found = _forbidden_in(inner, f"{path}.{i}")
            if found:
                return found
    return None


class _Model(BaseModel):
    # Extensible (v2): una clave que esta versión no conoce se acepta y se conserva al
    # escribir, para que un catálogo de una versión posterior no se rechace ni pierda
    # nada al pasar por esta. Salvo las de FORBIDDEN_KEYS, en ningún nivel.
    model_config = ConfigDict(
        extra="allow",
        frozen=True,
        json_schema_extra={"propertyNames": {"not": {"enum": _SCHEMA_FORBIDDEN}}},
    )

    @model_validator(mode="after")
    def _sin_claves_prohibidas(self) -> Any:
        found = _forbidden_in(dict(self.model_extra or {}), "")
        if found:
            raise ValueError(
                f"el catálogo nunca lleva «{found}»: ni datos de la conexión ni "
                "credenciales ni valores de las filas"
            )
        return self


class ColumnClassification(_Model):
    """La sensibilidad sugerida para una columna al extraerla.

    Sale de las reglas de clasificación (``scavengr.rules``) con el nombre de la
    columna y el de su tabla; nunca de los datos. Es una sugerencia: no reemplaza la
    revisión del responsable del tratamiento.

    Attributes:
        level: ``CRÍTICO``, ``ALTO``, ``MEDIO`` o ``BAJO``.
        category: Clave de la categoría en las reglas (``personal``, ``pago``…).
        confidence: De 0 a 1; alta desde 0,8 y media desde 0,5.
        explanation: Por qué, en una o varias frases.
        sources: Identificadores de las citas legales (``docs/legal/fuentes.md``).
        package: Paquete de reglas de la categoría (``co-ley1581``…).
        term: Término que decidió, con ``_`` entre palabras, o ``None``.
        evidence: Los conteos del muestreo, si se pidió (``SampleEvidence``).
    """

    level: Literal["CRÍTICO", "ALTO", "MEDIO", "BAJO"]
    category: str
    confidence: float = Field(ge=0, le=1)
    explanation: str
    sources: list[str] = []
    package: str
    term: str | None = None
    evidence: SampleEvidence | None = None


class SampleEvidence(_Model):
    """Lo que vio el muestreo (``extract --sample``) en una columna: conteos, nunca
    los valores.

    Attributes:
        sampled_rows: Filas leídas (como mucho, las pedidas).
        non_null: Cuántas tenían un valor no vacío.
        pattern_matches: Cuántos valores pasan cada validador (``luhn``, ``nit``,
            ``email``, ``cedula``, ``phone``); solo los que pasó alguno.
    """

    sampled_rows: int = Field(ge=0)
    non_null: int = Field(ge=0)
    pattern_matches: dict[str, int] = {}


class Column(_Model):
    """Una columna, en su posición dentro de la tabla.

    Attributes:
        name: Nombre de la columna.
        position: Posición en la tabla, desde 1.
        type: El tipo tal como lo da el motor, con longitud y precisión
            (``character varying(100)``, ``decimal(12,2)``).
        nullable: Si acepta ``NULL``.
        default: El valor por defecto como texto, o ``None``.
        comment: El comentario de la columna, o ``None``.
        classification: La sensibilidad sugerida al extraer, o ``None`` en un
            catálogo que no la trae (de la 0.5.0 o leído de un DBML ajeno).
    """

    name: str
    position: int = Field(ge=1)
    type: str
    nullable: bool
    default: str | None = None
    comment: str | None = None
    classification: ColumnClassification | None = None


class PrimaryKey(_Model):
    """La llave primaria, con sus columnas en el orden de la restricción."""

    name: str | None = None
    columns: list[str] = Field(min_length=1)


class UniqueConstraint(_Model):
    """Una restricción UNIQUE, con sus columnas en orden."""

    name: str | None = None
    columns: list[str] = Field(min_length=1)


class ForeignKey(_Model):
    """Una llave foránea: columnas de origen y de destino emparejadas por posición."""

    name: str | None = None
    columns: list[str] = Field(min_length=1)
    referred_schema: str
    referred_table: str
    referred_columns: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _same_length(self) -> ForeignKey:
        if len(self.columns) != len(self.referred_columns):
            raise ValueError(
                f"La FK {self.name or ''} tiene {len(self.columns)} columnas de origen "
                f"y {len(self.referred_columns)} de destino"
            )
        return self


class IndexElement(_Model):
    """Un elemento de un índice: una columna o una expresión, nunca las dos."""

    column: str | None = None
    expression: str | None = None

    @model_validator(mode="after")
    def _one_of(self) -> IndexElement:
        if (self.column is None) == (self.expression is None):
            raise ValueError("un elemento de índice es una columna o una expresión")
        return self


class Index(_Model):
    """Un índice: sus elementos en orden y las columnas ``INCLUDE`` aparte."""

    name: str | None = None
    unique: bool = False
    method: str | None = None
    elements: list[IndexElement] = Field(min_length=1)
    include: list[str] = Field(default_factory=list)


class TableStats(_Model):
    """Volumen de una tabla según las estadísticas del motor; nunca valores de filas.

    Reservado en v1 antes de la 0.5.0; la fuente lo llena desde la Fase 2. Lo que el
    motor no da va como ``null``, nunca como cero.

    Attributes:
        rows: Filas. Estimado salvo que ``rows_exact`` sea True.
        rows_exact: True si se contaron (``COUNT(*)``); False si es la estimación del
            motor.
        data_bytes: Espacio de los datos.
        index_bytes: Espacio de los índices.
        total_bytes: Espacio total que informa el motor (puede sumar más que datos e
            índices: TOAST en PostgreSQL, por ejemplo).
        source: De dónde salieron las cifras (``pg_class``,
            ``information_schema.TABLES``, ``sys.dm_db_partition_stats``, ``count``…).
        as_of: Cuándo actualizó el motor esas estadísticas, si lo dice.
    """

    rows: int | None = Field(default=None, ge=0)
    rows_exact: bool = False
    data_bytes: int | None = Field(default=None, ge=0)
    index_bytes: int | None = Field(default=None, ge=0)
    total_bytes: int | None = Field(default=None, ge=0)
    source: str
    as_of: AwareDatetime | None = None

    @field_validator("as_of")
    @classmethod
    def _to_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value else value


class Table(_Model):
    """Una tabla, vista o partición, identificada por ``(schema, name)``.

    En JSON el esquema va en ``schema``; en Python, en ``schema_name`` (``schema`` es
    un nombre reservado de Pydantic).
    """

    model_config = ConfigDict(
        extra="allow",
        frozen=True,
        populate_by_name=True,
        json_schema_extra={"propertyNames": {"not": {"enum": _SCHEMA_FORBIDDEN}}},
    )

    schema_name: str = Field(alias="schema")
    name: str
    kind: Literal[
        "table", "partitioned_table", "partition", "view", "foreign_table"
    ] = "table"
    partition_of: str | None = None
    comment: str | None = None
    columns: list[Column]
    primary_key: PrimaryKey | None = None
    foreign_keys: list[ForeignKey] = Field(default_factory=list)
    unique_constraints: list[UniqueConstraint] = Field(default_factory=list)
    indexes: list[Index] = Field(default_factory=list)
    stats: TableStats | None = None


class Source(_Model):
    """De dónde salió el catálogo. Sin host, puerto ni usuario: un catálogo se
    comparte.

    Attributes:
        engine: El motor, o ``None`` si el catálogo viene de un DBML que no lo dice (o
            dice uno que Scavengr no escanea); el aviso ``from_dbml`` lo explica.
        database: El nombre de la base, o ``None`` si viene de un DBML que no lo trae.
        server_version: La versión del servidor, si se conoce.
    """

    engine: Literal["postgresql", "mysql", "mssql"] | None
    database: str | None
    server_version: str | None = None


class Generator(_Model):
    """Quién escribió el catálogo."""

    name: Literal["scavengr"] = "scavengr"
    version: str


class Unextracted(_Model):
    """Un objeto que la base tiene y esta versión no extrae."""

    kind: UnextractedKind
    name: str


class CatalogWarning(_Model):
    """Algo que no se pudo ver o procesar: el catálogo puede estar incompleto.

    Attributes:
        code: Código estable, para filtrar sin interpretar el mensaje.
        message: El mismo mensaje que muestra la consola, en español.
        objects: Los objetos afectados (``esquema.tabla`` o ``esquema.tabla.columna``).
    """

    code: WarningCode
    message: str
    objects: list[str] = Field(default_factory=list)


class Catalog(_Model):
    """Los metadatos de una base: el contrato ``scavengr.catalog/v2``.

    ``extracted_at`` es ``None`` solo si el catálogo viene de un DBML que no dice
    cuándo se extrajo; el aviso ``from_dbml`` lo explica.
    """

    schema_version: Literal["scavengr.catalog/v2"] = SCHEMA_VERSION
    generator: Generator
    source: Source
    extracted_at: AwareDatetime | None
    tables: list[Table]
    unextracted: list[Unextracted] = Field(default_factory=list)
    warnings: list[CatalogWarning] = Field(default_factory=list)

    @field_validator("schema_version", mode="before")
    @classmethod
    def _version(cls, value: Any) -> Any:
        if value == "scavengr.catalog/v1":
            return SCHEMA_VERSION  # v2 contiene a v1
        if value != SCHEMA_VERSION:
            raise ValueError(
                f"esta versión de Scavengr lee {' y '.join(READABLE_VERSIONS)}; el "
                f"catálogo dice {value!r}"
            )
        return value

    @field_validator("extracted_at")
    @classmethod
    def _to_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value else value

    @model_validator(mode="after")
    def _unique_tables(self) -> Catalog:
        seen: set[tuple[str, str]] = set()
        for table in self.tables:
            key = (table.schema_name, table.name)
            if key in seen:
                raise ValueError(f"tabla repetida: {table.schema_name}.{table.name}")
            seen.add(key)
        return self

    def to_json(self) -> str:
        """El catálogo en JSON compacto (una línea), con los campos vacíos como
        ``null``.

        Sin sangría pesa cerca de la mitad: 100 000 columnas con su clasificación
        ocupan unos 34 MiB en lugar de 57, lejos del límite de lectura de 64 MiB. Para
        leerlo a mano, ``python -m json.tool esquema.json``.
        """
        return self.model_dump_json(by_alias=True) + "\n"


def parse_catalog(data: str | bytes) -> Catalog:
    """Lee un catálogo en JSON (``scavengr.catalog/v2`` o ``v1``) y lo valida.

    Args:
        data: El JSON del catálogo.

    Returns:
        Catalog: El catálogo validado.

    Raises:
        InvalidCatalog: Si no es JSON o no cumple el contrato; el mensaje dice qué
            campo falla.
    """
    try:
        return Catalog.model_validate_json(data)
    except ValidationError as e:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'catálogo'}: {err['msg']}"
            for err in e.errors()
        )
        raise InvalidCatalog(
            f"El catálogo no cumple {SCHEMA_VERSION}: {problems}"
        ) from e


def read_catalog_file(path: str, *, max_bytes: int | None = None) -> Catalog:
    """Lee un catálogo de un archivo JSON (``extract -o esquema.json``).

    Args:
        path: Ruta del archivo.
        max_bytes: Tamaño máximo que se lee. Por defecto,
            :data:`~scavengr.utils.input_limits.MAX_CATALOG_BYTES` (64 MiB).

    Returns:
        Catalog: El catálogo validado.

    Raises:
        FileNotFoundError: Si el archivo no existe.
        InputTooLarge: Si pesa más que ``max_bytes``.
        InvalidCatalog: Si no es JSON o no cumple el contrato.
    """
    try:
        data = input_limits.read_bytes(
            path,
            max_bytes=input_limits.MAX_CATALOG_BYTES
            if max_bytes is None
            else max_bytes,
            label="el catálogo",
            hint="Desde Python, read_catalog_file(ruta, max_bytes=...) acepta otro "
            "límite.",
        )
    except builtins.FileNotFoundError as e:
        raise FileNotFoundError(path, "catálogo") from e
    return parse_catalog(data)


def json_schema() -> dict[str, Any]:
    """El JSON Schema del contrato, el mismo que se publica en
    :data:`JSON_SCHEMA_URL`."""
    schema = Catalog.model_json_schema(by_alias=True)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": JSON_SCHEMA_URL,
        **schema,
        "title": SCHEMA_VERSION,
        "description": "Metadatos de una base de datos extraídos por Scavengr.",
    }
