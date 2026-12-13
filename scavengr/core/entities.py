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
Date: 2025-09-26
Version: 0.0.1
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from scavengr.utils.exceptions import ValidationError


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
    """

    name: str
    type: str
    is_pk: bool = False
    is_nullable: bool = True
    default: Optional[str] = None
    note: Optional[str] = None
    ref_table: Optional[str] = None
    ref_column: Optional[str] = None
    attributes: List[str] = field(default_factory=list)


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
    """

    name: str
    columns: List[Column] = field(default_factory=list)
    schema: Optional[str] = None
    note: Optional[str] = None
    is_master: bool = False
    indexes: List[Index] = field(default_factory=list)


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
    columns: List[str] = field(default_factory=list)
    ref_columns: List[str] = field(default_factory=list)
    constraint_name: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.columns:
            self.columns = [self.from_column]
        if not self.ref_columns:
            self.ref_columns = [self.to_column]
        if len(self.columns) != len(self.ref_columns):
            raise ValueError(
                f"La FK {self.from_table} -> {self.to_table} tiene {len(self.columns)} "
                f"columnas de origen y {len(self.ref_columns)} de destino"
            )

    @property
    def is_composite(self) -> bool:
        """True si la FK tiene más de una columna."""
        return len(self.columns) > 1

    def column_pairs(self) -> List[Tuple[str, str]]:
        """Pares (columna origen, columna destino) en el orden de la restricción."""
        return list(zip(self.columns, self.ref_columns))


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
    """

    table: str
    columns: List[str]
    name: Optional[str] = None
    unique: bool = False
    index_type: Optional[str] = None
    schema: Optional[str] = None
    expressions: List[bool] = field(default_factory=list)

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

    tables: List[Table] = field(default_factory=list)
    relationships: List[Relationship] = field(default_factory=list)
    indexes: List[Index] = field(default_factory=list)
    name: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
