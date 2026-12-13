"""scavengr.infrastructure.formatters.dbml_formatter
====================================================

Formateador de DBML para Scavengr.
Convierte entidades de dominio (DatabaseSchema) a formato DBML.
Implementa IFormatter del dominio.

Author: Json Rivera
Date: 2025-09-26
Version: 0.0.1
"""

import re
from datetime import datetime
from typing import Any, Dict, List, Optional


def _needs_escaping(identifier: str) -> bool:
    """
    Determinar si un identificador DBML necesita escaparse con comillas.

    DBML requiere comillas si el identificador:
    - Contiene espacios
    - Contiene caracteres especiales (excepto _ y números después del primer carácter)
    - Es una palabra reservada
    - Contiene CamelCase (cualquier mayúscula después del primer carácter)

    Args:
        identifier: El nombre a verificar

    Returns:
        bool: True si necesita escaparse
    """
    if not identifier:
        return False

    # Palabras reservadas DBML/SQL
    reserved_words = {
        "table",
        "database",
        "project",
        "ref",
        "indexes",
        "index",
        "pk",
        "note",
        "type",
        "unique",
        "default",
        "null",
        "not",
        "true",
        "false",
        "as",
        "on",
    }

    if identifier.lower() in reserved_words:
        return True

    # Contiene espacios
    if " " in identifier:
        return True

    # Contiene caracteres especiales (excepto _ )
    if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", identifier):
        return True

    # Contiene CamelCase (mayúscula que no es al inicio)
    if re.search(r"[a-z][A-Z]", identifier):
        return True

    return False


def _escape_table_name(full_name: str) -> str:
    """
    ``schema.tabla`` con comillas solo en la parte que las necesita.

    A diferencia de las columnas, un nombre de tabla en camelCase no se cita: DBML lo
    acepta tal cual. Sí se citan los que tienen espacios u otros caracteres, y las
    palabras reservadas (``dbo."Order Details"``). El esquema es lo que va antes del
    primer punto, como lo arma ``extract``.
    """
    parts = full_name.split(".", 1)
    return ".".join(
        _escape_identifier(part)
        if not re.match(r"^[A-Za-z_]\w*$", part) or _needs_escaping(part.lower())
        else part
        for part in parts
    )


def _points_to_itself(rel: Any) -> bool:
    """True si la FK va de unas columnas a esas mismas columnas (DBML no lo admite)."""
    columns = getattr(rel, "columns", None) or [rel.from_column]
    ref_columns = getattr(rel, "ref_columns", None) or [rel.to_column]
    return bool(rel.from_table == rel.to_table and columns == ref_columns)


def _is_composite(rel: Any) -> bool:
    """True si la relación tiene más de una columna."""
    return len(getattr(rel, "columns", None) or [rel.from_column]) > 1


def _escape_identifier(identifier: str) -> str:
    """
    Escapar un identificador DBML si es necesario.

    Args:
        identifier: El nombre a escapar

    Returns:
        str: Identificador escapado con comillas si es necesario
    """
    if _needs_escaping(identifier):
        # Escapar comillas dentro del identificador
        escaped = identifier.replace('"', '\\"')
        return f'"{escaped}"'
    return identifier


# Los únicos tipos de índice que admite DBML; el resto (clustered, gin...) se omite
_DBML_INDEX_TYPES = {"btree", "hash"}


def _format_index(idx: Any) -> str:
    """
    Una línea del bloque ``indexes``: ``(col, `expresión`) [type: btree, unique, name: '...']``.

    Las expresiones van entre comillas invertidas (A3). DBML no admite escapar una
    comilla invertida dentro de la expresión, así que se quitan las que MySQL usa
    para citar identificadores (``lower(`nombre`)`` → ``lower(nombre)``).
    """
    parts = []
    for column, is_expression in zip(idx.columns, idx.expressions):
        if is_expression:
            parts.append(f"`{column.replace('`', '')}`")
        else:
            parts.append(_escape_identifier(column))

    attrs = []
    if idx.index_type and idx.index_type.lower() in _DBML_INDEX_TYPES:
        attrs.append(f"type: {idx.index_type.lower()}")
    if idx.unique:
        attrs.append("unique")
    if idx.name:
        name_escaped = idx.name.replace("'", "\\'")
        attrs.append(f"name: '{name_escaped}'")

    attr_str = f" [{', '.join(attrs)}]" if attrs else ""
    return f"({', '.join(parts)}){attr_str}"


def _normalize_postgresql_type(col_type: str) -> str:
    """
    Normalizar tipos PostgreSQL para compatibilidad con DBML.

    PostgreSQL utiliza tipos con espacios (ej: 'timestamp without time zone')
    que deben escaparse o simplificarse en DBML.

    ESTRATEGIA:
    1. Si el tipo tiene espacios, intentar mapear a versión simplificada
    2. Si está mapeado y tiene parámetros, preservarlos
    3. Si no está mapeado pero tiene espacios, escapar todo con comillas
    4. Si no tiene espacios, retornar tal cual

    Args:
        col_type: Tipo PostgreSQL original

    Returns:
        str: Tipo normalizado para DBML
    """
    if not col_type:
        return col_type

    col_type_clean = col_type.strip()
    col_type_lower = col_type_clean.lower()

    # Mapeo de tipos PostgreSQL complejos a versiones simplificadas
    # NOTA: Estos son los tipos base SIN parámetros
    type_mappings = {
        "timestamp without time zone": "timestamp",
        "timestamp with time zone": "timestamptz",
        "character varying": "varchar",
        "double precision": "float8",
    }

    # Si el tipo NO contiene espacios, retornar sin cambios
    if " " not in col_type_lower:
        return col_type_clean

    # El tipo contiene espacios - intentar normalizar
    for original_type, simplified_type in type_mappings.items():
        # Buscar el tipo base (sin parámetros)
        if col_type_lower.startswith(original_type):
            # Extraer parámetros si existen (ej: character varying(100) -> (100))
            params_match = re.search(r"\(.*\)$", col_type_clean)
            params = params_match.group(0) if params_match else ""

            # Retornar tipo simplificado + parámetros
            return simplified_type + params

    # El tipo tiene espacios pero NO está en el mapeo
    # Escapar completamente con comillas
    escaped = col_type_clean.replace('"', '\\"')
    return f'"{escaped}"'


class DBMLFormatter:
    """Formateador para generar archivos DBML a partir de entidades de dominio.

    Convierte DatabaseSchema con sus tablas, columnas, relaciones e índices
    en sintaxis DBML válida conforme a la especificación de dbdiagram.io.
    """

    def __init__(
        self, schema: Optional[Any] = None, metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Inicializar el formateador con schema y/o metadata.

        Args:
            schema: DatabaseSchema (entidad de dominio principal)
            metadata: Diccionario opcional con metadata adicional (source_system, database_info)
        """
        self.schema = schema
        self.metadata = metadata or {}

    def format(self) -> str:
        """
        Generar el contenido DBML a partir del schema de dominio.

        Returns:
            str: Contenido DBML generado

        Raises:
            ValueError: Si no hay schema disponible
        """
        if not self.schema:
            raise ValueError("Se requiere un DatabaseSchema para generar DBML")

        dbml_content = []

        # Comentario de encabezado
        dbml_content.append("// DBML generado por Scavengr")
        dbml_content.append(
            f"// Fecha: {self.metadata.get('extraction_date', datetime.now().isoformat())}"
        )
        dbml_content.append("")

        # Agregar objeto Project
        source_system = self.metadata.get("source_system", {})
        db_info = self.metadata.get("database_info", {})

        # Calcular métricas desde el schema
        tables_count = len(self.schema.tables)
        columns_count = sum(len(table.columns) for table in self.schema.tables)
        relationships_count = len(self.schema.relationships)
        indexes_count = len(self.schema.indexes)

        dbml_content.append(f'Project "{source_system.get("name", "Unknown")}" {{')
        dbml_content.append(f'  database_type: "{db_info.get("type", "unknown")}"')
        dbml_content.append("  note: '''")
        dbml_content.append(
            f'    # "{db_info.get("database", "Unknown")}" Base de Datos'
        )
        dbml_content.append(f"\t\t* {tables_count} Tablas")
        dbml_content.append(f"\t\t* {columns_count} Campos")
        dbml_content.append(f"    * Relaciones: {relationships_count}")
        dbml_content.append(f"    * Índices: {indexes_count}")
        dbml_content.append(
            f'    * Escaneado por Scavengr - {datetime.now().strftime("%Y-%m-%d")}'
        )
        dbml_content.append("  '''")
        dbml_content.append("}")
        dbml_content.append("")

        # Formatear tablas desde schema
        for table in self.schema.tables:
            dbml_content.extend(self._format_table(table))
            dbml_content.append("")

        # Las FK de una columna van inline (ref: > ...); las compuestas, que DBML no
        # admite inline, van como Ref de nivel superior con sus columnas en orden
        composite = [
            rel
            for rel in self.schema.relationships
            if _is_composite(rel) and not _points_to_itself(rel)
        ]
        for rel in composite:
            dbml_content.append(self._format_relationship(rel))
        if composite:
            dbml_content.append("")

        # Lo que la base tiene y DBML no admite va comentado, nunca se calla
        to_itself = [rel for rel in self.schema.relationships if _points_to_itself(rel)]
        if to_itself:
            dbml_content.append(
                "// FK de una columna hacia sí misma: la base las acepta, DBML no "
                "(\"Two endpoints are the same\")"
            )
            for rel in to_itself:
                name = getattr(rel, "constraint_name", None)
                dbml_content.append(f"// {self._format_relationship(rel, name)}")
            dbml_content.append("")

        return "\n".join(dbml_content)

    def _format_table(self, table: Any) -> List[str]:
        """
        Formatear una tabla desde entidad de dominio.

        Args:
            table: Entidad Table del dominio con sus columnas

        Returns:
            List[str]: Líneas DBML de la tabla
        """
        lines = []
        table_name = (
            f"{table.schema}.{table.name}"
            if hasattr(table, "schema") and table.schema
            else table.name
        )
        lines.append(f"Table {_escape_table_name(table_name)} {{")

        # Obtener foreign keys que apuntan desde esta tabla para agregar refs inline
        table_fks = self._get_table_foreign_keys(table)

        # Columnas
        for col in table.columns:
            # [POSTGRESQL FIX] Escapar nombres de columnas con CamelCase o caracteres especiales
            col_name_escaped = _escape_identifier(col.name)

            # [POSTGRESQL FIX] Normalizar tipos de datos PostgreSQL (timestamp without time zone -> timestamp)
            col_type_normalized = _normalize_postgresql_type(col.type)

            col_line = f"  {col_name_escaped} {col_type_normalized}"
            attrs = []

            # Primary Key
            if col.is_pk:
                attrs.append("pk")

            # Nullability
            if not col.is_nullable:
                attrs.append("not null")

            # Foreign Key - Verificar si esta columna es una FK
            if col.name in table_fks:
                ref_table, ref_column = table_fks[col.name]
                attrs.append(
                    f"ref: > {_escape_table_name(ref_table)}.{_escape_identifier(ref_column)}"
                )

            # Default value
            if col.default:
                # Limpiar y formatear el valor por defecto
                default_val = str(col.default).strip()

                # Eliminar saltos de línea y espacios múltiples
                default_val = re.sub(r"\s+", " ", default_val)

                # Eliminar paréntesis externos si los hay
                default_val = re.sub(r"^\((.*)\)$", r"\1", default_val)

                if default_val and default_val.upper() != "NULL":
                    # Para definiciones complejas de SQL Server (CREATE DEFAULT, etc)
                    # extraer solo el valor final después de "AS"
                    if "create default" in default_val.lower():
                        match = re.search(r"\bas\s+(.+)$", default_val, re.IGNORECASE)
                        if match:
                            default_val = match.group(1).strip()

                    attrs.append(f"default: `{default_val}`")

            # Note/Comment
            if hasattr(col, "note") and col.note:
                # Escapar comillas simples en la nota
                note_escaped = str(col.note).replace("'", "\\'")
                attrs.append(f"note: '{note_escaped}'")

            if attrs:
                col_line += f" [{', '.join(attrs)}]"
            lines.append(col_line)

        # Bloque de índices agrupados para esta tabla
        table_indexes = self._get_table_indexes(table)
        if table_indexes:
            lines.append("")
            lines.append("  indexes {")
            for idx in table_indexes:
                lines.append(f"    {_format_index(idx)}")

            lines.append("  }")

        lines.append("}")
        return lines

    def _get_table_foreign_keys(self, table: Any) -> Dict[str, tuple[Any, Any]]:
        """
        Obtener foreign keys que salen de esta tabla.

        Args:
            table: Entidad Table

        Returns:
            Dict[str, tuple[Any, Any]]: Mapeo de columna_origen -> (tabla_destino, columna_destino)
        """
        fks = {}
        table_schema = table.schema if hasattr(table, "schema") else None
        full_table_name = f"{table_schema}.{table.name}" if table_schema else table.name

        # Solo las FK de una columna que salen de esta misma tabla: se compara el nombre
        # completo (schema.tabla), nunca solo el de la tabla
        if self.schema and hasattr(self.schema, "relationships"):
            for rel in self.schema.relationships:
                if (
                    rel.from_table == full_table_name
                    and not _is_composite(rel)
                    and not _points_to_itself(rel)
                ):
                    fks[rel.from_column] = (rel.to_table, rel.to_column)

        return fks

    def _get_table_indexes(self, table: Any) -> List[Any]:
        """
        Obtener índices de esta tabla desde el schema.

        Args:
            table: Entidad Table

        Returns:
            List[Any]: Lista de índices de la tabla
        """
        table_schema = table.schema if hasattr(table, "schema") else None
        full_table_name = f"{table_schema}.{table.name}" if table_schema else table.name

        # Se compara el nombre completo (schema.tabla), nunca solo el de la tabla (A2)
        table_indexes = []
        if self.schema and hasattr(self.schema, "indexes"):
            for idx in self.schema.indexes:
                if idx.full_table == full_table_name:
                    table_indexes.append(idx)

        return table_indexes

    def _format_relationship(self, rel: Any, name: Optional[str] = None) -> str:
        """
        Formatear relación desde entidad de dominio.

        Args:
            rel: Entidad Relationship del dominio

        Returns:
            str: Línea DBML de la relación
        """
        rel_type = getattr(rel, "relationship_type", ">")
        columns = getattr(rel, "columns", None) or [rel.from_column]
        ref_columns = getattr(rel, "ref_columns", None) or [rel.to_column]
        from_table = _escape_table_name(rel.from_table)
        to_table = _escape_table_name(rel.to_table)
        if len(columns) == 1:
            source = f"{from_table}.{_escape_identifier(columns[0])}"
            target = f"{to_table}.{_escape_identifier(ref_columns[0])}"
        else:
            source = f"{from_table}.({', '.join(_escape_identifier(c) for c in columns)})"
            target = f"{to_table}.({', '.join(_escape_identifier(c) for c in ref_columns)})"
        label = f" {_escape_identifier(name)}" if name else ""
        return f"Ref{label}: {source} {rel_type} {target}"

    def save_to_file(self, output_path: str) -> None:
        """
        Generar y guardar el archivo DBML.

        Args:
            output_path: Ruta donde guardar el archivo DBML
        """
        dbml_content = self.format()

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(dbml_content)
