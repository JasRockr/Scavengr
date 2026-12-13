"""
Módulo para el análisis de archivos DBML.
Parsea archivos DBML y genera una estructura de datos que representa el esquema.
Este módulo combina las mejores características para procesar archivos DBML de manera robusta.

Author: Json Rivera
Date: 2025-09-26
Version: 0.0.1
"""

import os
import re
from typing import Any, Dict, List, Optional, Tuple

from scavengr.core.entities import Column, Relationship, Table


# Un identificador DBML: palabra o texto entre comillas dobles
_IDENT = r'(?:"[^"]+"|[\w]+)'
# Extremo de una Ref: schema.tabla.columna, tabla.columna o schema.tabla.(a, b)
_ENDPOINT = rf"(?:{_IDENT}\.)+(?:{_IDENT}|\([^)]*\))"
_REF_LINE = re.compile(
    rf"^\s*Ref(?:\s+{_IDENT})?\s*:\s*(?P<source>{_ENDPOINT})\s*(?P<type><>|[<>-])\s*"
    rf"(?P<target>{_ENDPOINT})",
    re.MULTILINE | re.IGNORECASE,
)


def _unquote(identifier: str) -> str:
    identifier = identifier.strip()
    if len(identifier) >= 2 and identifier[0] == identifier[-1] == '"':
        return identifier[1:-1]
    return identifier


def _split_endpoint(endpoint: str) -> Tuple[str, List[str]]:
    """``ventas.items.(a, b)`` -> (``ventas.items``, [a, b]); ``t.c`` -> (``t``, [c])."""
    endpoint = endpoint.strip()
    if endpoint.endswith(")") and ".(" in endpoint:
        table_part, cols_part = endpoint.rsplit(".(", 1)
        columns = [_unquote(c) for c in cols_part[:-1].split(",") if c.strip()]
    else:
        parts = re.findall(_IDENT, endpoint)
        table_part, columns = ".".join(parts[:-1]), [_unquote(parts[-1])] if parts else []
    table = ".".join(_unquote(part) for part in re.findall(_IDENT, table_part))
    return table, columns


# Lo que sigue a los elementos de un índice: atributos opcionales y un comentario `//`
_INDEX_TAIL = r"\s*(?:\[(.*)\])?\s*(?://.*)?$"


def _split_index_line(line: str) -> Optional[Tuple[List[Tuple[str, bool]], str]]:
    """
    Separa una línea del bloque ``indexes`` en sus elementos y sus atributos.

    ``(a, `coalesce(b, 0)`) [unique]`` -> ([("a", False), ("coalesce(b, 0)", True)],
    "unique"). Las comas y paréntesis dentro de una expresión (entre comillas
    invertidas) o de un nombre entre comillas dobles no cuentan como separadores.
    Una línea sin paréntesis es un índice de una sola columna: ``email [unique]``.

    Returns:
        Optional[Tuple[List[Tuple[str, bool]], str]]: Los elementos (texto, es
        expresión) y el texto de los atributos; None si la línea no es un índice.
    """
    line = line.strip()
    if not line.startswith("("):
        match = re.match(rf"^(`[^`]*`|\"[^\"]+\"|[\w]+){_INDEX_TAIL}", line)
        if not match:
            return None
        item = match.group(1)
        if item.startswith("`"):
            return [(item[1:-1], True)], match.group(2) or ""
        return [(_unquote(item), False)], match.group(2) or ""

    items: List[Tuple[str, bool]] = []
    current = ""
    quote: Optional[str] = None
    is_expression = False
    for pos in range(1, len(line)):
        char = line[pos]
        if quote:
            if char == quote:
                quote = None
            else:
                current += char
            continue
        if char in "`\"":
            quote = char
            is_expression = is_expression or char == "`"
        elif char in ",)":
            if current.strip():
                text = current.strip()
                items.append((text, True) if is_expression else (_unquote(text), False))
            current, is_expression = "", False
            if char == ")":
                attrs = re.match(_INDEX_TAIL, line[pos + 1 :])
                return (items, attrs.group(1) or "") if attrs else None
        else:
            current += char
    return None


class DBMLParser:
    """
    Clase para parsear archivos DBML y generar una estructura de datos representativa.
    """

    def __init__(self, dbml_file_path: str) -> None:
        """
        Inicializa el parser con la ruta al archivo DBML.

        Args:
            dbml_file_path: Ruta al archivo DBML
        """
        self.dbml_file_path = dbml_file_path
        self.tables: Dict[str, Any] = {}
        self.relationships: List[Any] = []
        self.indexes: List[Any] = []

    def parse(self) -> Dict[str, Any]:
        """
        Parsea el archivo DBML y devuelve un diccionario con la estructura del esquema.
        Versión robusta con mejor validación y manejo de errores.

        Returns:
            Dict[str, Any]: Estructura del esquema de la base de datos

        Raises:
            FileNotFoundError: Si el archivo DBML no existe
            ValueError: Si el formato del archivo DBML es inválido
        """
        if not os.path.exists(self.dbml_file_path):
            raise FileNotFoundError(
                f"Archivo DBML no encontrado: {self.dbml_file_path}"
            )

        try:
            with open(self.dbml_file_path, "r", encoding="utf-8") as file:
                dbml_content = file.read()

            if not dbml_content.strip():
                raise ValueError(f"El archivo DBML está vacío: {self.dbml_file_path}")

            # Parsear tablas
            self._parse_tables(dbml_content)

            # Parsear relaciones
            self._parse_relationships(dbml_content)

            # Identificar tablas maestras basadas en relaciones
            self._identify_master_tables()

            # Convertir a lista de objetos Table para compatibilidad
            tables_list = list(self.tables.values())

            # Construir resultado con formato esperado por data_generator
            schema = {"tables": tables_list, "relationships": self.relationships}

            return schema
        except Exception as e:
            raise ValueError(f"Error al parsear el archivo DBML: {str(e)}")

    def _parse_tables(self, content: str) -> None:
        """
        Parsea las definiciones de tablas con mejor manejo de atributos.
        Versión robusta que combina ambas implementaciones.

        Args:
            content: Contenido del archivo DBML
        """
        # Regex robusto para encontrar bloques de tablas (incluyendo esquema.tabla)
        table_pattern = r"Table\s+([\w\.]+)\s*\{(.*?)\}"
        table_matches = re.findall(table_pattern, content, re.DOTALL)

        for table_name, table_content in table_matches:
            # Crear la tabla
            table = Table(name=table_name)

            # Parsear columnas con lógica robusta de /src
            columns = self._parse_columns(table_content, table_name)
            table.columns = columns

            # Parsear índices
            indexes = self._parse_indexes(table_content, table_name)
            table.indexes = indexes

            # Parsear nota de tabla
            table_note = self._parse_table_note(table_content)
            table.note = table_note

            self.tables[table_name] = table

    def _parse_columns(self, table_content: str, table_name: str) -> List[Column]:
        """
        Parsea las columnas con mejor detección de atributos y referencias.
        Combina la lógica robusta de ambas versiones.

        Args:
            table_content: Contenido de la definición de la tabla
            table_name: Nombre de la tabla

        Returns:
            List[Column]: Lista de columnas de la tabla
        """
        columns = []
        # Patrón robusto para capturar atributos complejos (de /src)
        column_pattern = r"(\w+)\s+([\w\(\)\,]+)\s*(?:\[(.*?)\])?"

        for line in table_content.split("\n"):
            line = line.strip()
            if not line or line.startswith("//"):
                continue

            # Saltar bloques de índices (se parsean por separado)
            if line.startswith("indexes"):
                break

            match = re.match(column_pattern, line)
            if match:
                name, data_type, attributes_str = match.groups()
                attributes_str = attributes_str or ""

                # Parsear atributos individuales
                attributes = [
                    attr.strip() for attr in attributes_str.split(",") if attr.strip()
                ]

                # Extraer referencia si existe (lógica de /src)
                ref_match = re.search(r'ref:\s*[<>-]*\s*([\w\."]+)', attributes_str)
                ref_table, ref_column = None, None
                if ref_match:
                    ref_full = ref_match.group(1).replace('"', "")
                    if "." in ref_full:
                        # Manejar referencias con esquema: schema.table.column
                        parts = ref_full.split(".")
                        if len(parts) == 3:
                            # schema.table.column → usar table.column como ref_table
                            ref_table = f"{parts[0]}.{parts[1]}"
                            ref_column = parts[2]
                        elif len(parts) == 2:
                            # table.column
                            ref_table, ref_column = parts
                        else:
                            # Más de 3 partes o formato inválido, tomar últimos 2
                            ref_table = ".".join(parts[:-1])
                            ref_column = parts[-1]
                    else:
                        # Auto-referencia
                        ref_table = table_name
                        ref_column = ref_full

                column = Column(
                    name=name.strip(),
                    type=data_type.strip(),
                    is_pk="pk" in attributes_str
                    or "primary key" in attributes_str.lower(),
                    is_nullable="not null" not in attributes_str.lower(),
                    note=None,
                    ref_table=ref_table,
                    ref_column=ref_column,
                    attributes=attributes,  # Mantenemos para compatibilidad
                )
                columns.append(column)

        return columns

    def _parse_indexes(self, table_content: str, table_name: str) -> List[Any]:
        """
        Parsea los bloques de índices en una tabla.

        Args:
            table_content: Contenido de la definición de la tabla
            table_name: Nombre de la tabla

        Returns:
            List[Any]: Lista de objetos Index
        """
        from scavengr.core.entities import Index

        indexes = []
        in_indexes_block = False

        for line in table_content.split("\n"):
            line = line.strip()

            # Detectar inicio de bloque indexes
            if line.startswith("indexes"):
                in_indexes_block = True
                continue

            # Detectar fin de bloque indexes
            if in_indexes_block and line == "}":
                break

            # Parsear índice dentro del bloque
            if in_indexes_block and line and not line.startswith("//"):
                # (col1, `expresión`) [type: btree, name: 'idx_name', unique]
                parsed = _split_index_line(line)

                if parsed:
                    items, attrs_str = parsed

                    # Parsear atributos
                    index_type = None
                    index_name = None
                    is_unique = False

                    if attrs_str:
                        # Buscar type
                        type_match = re.search(r"type:\s*(\w+)", attrs_str)
                        if type_match:
                            index_type = type_match.group(1).upper()

                        # Buscar name
                        name_match = re.search(
                            r"name:\s*['\"]([^'\"]+)['\"]", attrs_str
                        )
                        if name_match:
                            index_name = name_match.group(1)

                        # `unique` como atributo, no dentro del nombre (name: 'unique_x')
                        if re.search(r"(?:^|,)\s*unique\s*(?:,|$)", attrs_str, re.I):
                            is_unique = True

                    # Crear objeto Index
                    index = Index(
                        table=table_name,
                        columns=[text for text, _ in items],
                        expressions=[is_expression for _, is_expression in items],
                        name=index_name,
                        unique=is_unique,
                        index_type=index_type,
                    )
                    indexes.append(index)

        return indexes

    def _parse_table_note(self, table_content: str) -> Optional[str]:
        """
        Extraer comentarios de la tabla.

        Args:
            table_content: Contenido de la definición de la tabla

        Returns:
            Optional[str]: Comentario de la tabla si existe
        """
        # Buscar comentarios de tabla
        note_match = re.search(r"//\s*(.*?)$", table_content, re.MULTILINE)
        return note_match.group(1).strip() if note_match else None

    def _parse_relationships(self, content: str) -> None:
        """
        Parsea las llaves foráneas del DBML: las líneas ``Ref:`` de nivel superior,
        simples o compuestas (``Ref: s.t.(a, b) > s.u.(c, d)``), y las ``ref:`` que
        cada columna trae inline. Una FK que aparece de las dos formas se cuenta una vez.

        Args:
            content: Contenido del archivo DBML
        """
        for match in _REF_LINE.finditer(content):
            from_table, columns = _split_endpoint(match.group("source"))
            to_table, ref_columns = _split_endpoint(match.group("target"))
            if not from_table or not to_table or len(columns) != len(ref_columns):
                continue
            self._add_relationship(
                Relationship(
                    from_table=from_table,
                    from_column=columns[0],
                    to_table=to_table,
                    to_column=ref_columns[0],
                    relationship_type=match.group("type"),
                    columns=columns,
                    ref_columns=ref_columns,
                )
            )

        # Refs inline de cada columna ([ref: > schema.tabla.columna]) (N12)
        for table_name, table in self.tables.items():
            for col in table.columns:
                if col.ref_table and col.ref_column:
                    self._add_relationship(
                        Relationship(
                            from_table=table_name,
                            from_column=col.name,
                            to_table=col.ref_table,
                            to_column=col.ref_column,
                        )
                    )

    def _add_relationship(self, rel: Relationship) -> None:
        """Agrega la relación si no hay otra con el mismo origen (tabla y columnas)."""
        for existing in self.relationships:
            if existing.from_table == rel.from_table and existing.columns == rel.columns:
                return
        self.relationships.append(rel)

    def _identify_master_tables(self) -> None:
        """
        Identificar tablas maestras basadas en relaciones.
        Lógica robusta de /src.
        """
        # Tablas que son referenciadas por otras
        referenced_tables = set()
        for rel in self.relationships:
            if rel.to_table:
                referenced_tables.add(rel.to_table)

        # Marcar tablas como maestras
        for table_name in referenced_tables:
            if table_name in self.tables:
                self.tables[table_name].is_master = True

            # Verificar si tiene columnas PK que son referenciadas
            if table_name in self.tables:
                for col in self.tables[table_name].columns:
                    if col.is_pk and any(
                        rel.to_table == table_name and col.name in rel.ref_columns
                        for rel in self.relationships
                    ):
                        self.tables[table_name].is_master = True
                        break
