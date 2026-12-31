"""scavengr.core.entities
=========================

Entidades del dominio.
Define las estructuras de datos fundamentales del sistema.

Entidades:
- Column: Representa una columna en una tabla
- Table: Representa una tabla en el esquema
- Relationship: Representa una relación entre tablas
- Index: Representa un índice en una tabla
- DatabaseSchema: Representa el esquema completo de una base de datos

Author: Json Rivera
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scavengr.utils.exceptions import InvalidSchema, ValidationError


@dataclass
class Column:
    """Representa una columna en una tabla.

    Attributes:
        name: Nombre de la columna.
        type: Tipo de dato de la columna (VARCHAR, INTEGER, etc.).
        is_pk: True si la columna es clave primaria.
        is_nullable: True si la columna acepta valores NULL.
        default: Valor por defecto de la columna.
        note: Nota o comentario descriptivo sobre la columna.
        ref_table: Tabla referenciada si es clave foránea.
        ref_column: Columna referenciada si es clave foránea.
        attributes: Atributos adicionales de la columna.
        sample: Los conteos del muestreo (``SampleCounts``), si se muestreó.
    """

    name: str
    type: str
    is_pk: bool = False
    is_nullable: bool = True
    default: str | None = None
    note: str | None = None
    ref_table: str | None = None
    ref_column: str | None = None
    attributes: list[str] = field(default_factory=list)
    # Los conteos del muestreo, si el catálogo los trae (extract --sample)
    sample: SampleCounts | None = None


@dataclass(frozen=True)
class SampleCounts:
    """Lo que el muestreo vio en una columna: filas leídas, valores no nulos y
    cuántos pasan cada validador. Nunca los valores."""

    rows: int
    non_null: int
    matches: dict[str, int] = field(default_factory=dict)


# La primera línea de la nota de una vista en el DBML (DBML no tiene vistas)
VIEW_NOTE = "Vista en la base"


@dataclass
class Table:
    """Representa una tabla en el esquema.

    Attributes:
        name: Nombre de la tabla.
        columns: Lista de columnas que componen la tabla.
        schema: Nombre del esquema al que pertenece la tabla.
        note: Nota o comentario descriptivo sobre la tabla.
        is_master: True si la tabla es maestra (tablas de referencia).
        indexes: Lista de índices definidos en la tabla.
        comment: El comentario de la tabla en la base, sin lo que agrega la nota
            (vista, partición…). None si no tiene o si viene del parser de DBML.
        kind: ``table``, ``view``, ``partitioned_table``, ``partition`` o
            ``foreign_table`` (los del catálogo).
    """

    name: str
    columns: list[Column] = field(default_factory=list)
    schema: str | None = None
    note: str | None = None
    is_master: bool = False
    indexes: list[Index] = field(default_factory=list)
    comment: str | None = None
    kind: str = "table"

    @property
    def is_view(self) -> bool:
        """True si es una vista: el DBML las escribe como tabla con la nota
        :data:`VIEW_NOTE` en su primera línea (M2). Una vista no tiene PK."""
        return (self.note or "").split("\n", 1)[0] == VIEW_NOTE


@dataclass
class Relationship:
    """Representa una llave foránea: una restricción, con todas sus columnas en orden.

    Las tablas van con esquema (``ventas.pedidos``). En una FK compuesta, ``columns`` y
    ``ref_columns`` traen las columnas en el orden de la restricción, emparejadas por
    posición; ``from_column`` y ``to_column`` son la primera de cada lado, para quien
    solo maneja FK de una columna.

    Attributes:
        from_table: Tabla origen de la relación.
        from_column: Primera columna origen.
        to_table: Tabla destino de la relación.
        to_column: Primera columna destino.
        relationship_type: Tipo de relación (>, <, -, <>).
        columns: Columnas origen, en orden. Si se omite, ``[from_column]``.
        ref_columns: Columnas destino, en el mismo orden. Si se omite, ``[to_column]``.
        constraint_name: Nombre de la restricción en la base, si se conoce.
    """

    from_table: str
    from_column: str
    to_table: str
    to_column: str
    relationship_type: str = ">"
    columns: list[str] = field(default_factory=list)
    ref_columns: list[str] = field(default_factory=list)
    constraint_name: str | None = None

    def __post_init__(self) -> None:
        if not self.columns:
            self.columns = [self.from_column]
        if not self.ref_columns:
            self.ref_columns = [self.to_column]
        if len(self.columns) != len(self.ref_columns):
            raise InvalidSchema(
                f"La FK {self.from_table} -> {self.to_table} tiene {len(self.columns)} "
                f"columnas de origen y {len(self.ref_columns)} de destino"
            )

    @property
    def is_composite(self) -> bool:
        """True si la FK tiene más de una columna."""
        return len(self.columns) > 1

    def column_pairs(self) -> list[tuple[str, str]]:
        """Pares (columna origen, columna destino) en el orden de la restricción."""
        return list(zip(self.columns, self.ref_columns, strict=True))


@dataclass
class Index:
    """Representa un índice en una tabla.

    La tabla se identifica por ``(schema, table)``: con ``schema``, ``table`` es solo
    el nombre; sin él, ``table`` puede traer el nombre completo (``rrhh.clientes``),
    como lo guarda el parser de DBML.

    Attributes:
        table: Nombre de la tabla que contiene el índice.
        columns: Lista de columnas que componen el índice.
        name: Nombre del índice (opcional).
        unique: True si el índice es único.
        index_type: Tipo de índice (btree, hash, etc.). Opcional.
        schema: Esquema de la tabla. Opcional.
        expressions: Por cada elemento de ``columns``, True si es una expresión
            (``lower(email)``) y no una columna. Si se omite, todo son columnas.
        include: Columnas que el índice lleva sin ser parte de la clave (``INCLUDE``).
    """

    table: str
    columns: list[str]
    name: str | None = None
    unique: bool = False
    index_type: str | None = None
    schema: str | None = None
    expressions: list[bool] = field(default_factory=list)
    include: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.expressions:
            self.expressions = [False] * len(self.columns)
        elif len(self.expressions) != len(self.columns):
            raise ValidationError(
                f"Índice {self.name or self.table}: {len(self.columns)} columnas y "
                f"{len(self.expressions)} marcas de expresión"
            )

    @property
    def full_table(self) -> str:
        """``schema.tabla`` si se conoce el esquema; si no, ``table`` tal cual."""
        return f"{self.schema}.{self.table}" if self.schema else self.table


@dataclass
class DatabaseSchema:
    """Representa el esquema completo de una base de datos.

    Attributes:
        tables: Lista de tablas del esquema.
        relationships: Lista de relaciones entre tablas.
        indexes: Lista de índices definidos.
        name: Nombre del esquema o base de datos (opcional).
        metadata: Metadata adicional del esquema (opcional).
    """

    tables: list[Table] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    indexes: list[Index] = field(default_factory=list)
    name: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
