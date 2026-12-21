"""scavengr.infrastructure.formatters.dbml_formatter
====================================================

Escritura de DBML a partir de las entidades del dominio (``DatabaseSchema``).
Lo que DBML no puede representar va comentado o en una nota, y ``gaps`` lo informa.

Author: Json Rivera
"""

import re
from datetime import datetime
from typing import Any

from scavengr.utils.exceptions import InvalidSchema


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


def _full_name(table: Any) -> str:
    """``schema.tabla`` de una entidad Table (o solo ``tabla`` si no tiene esquema)."""
    schema = getattr(table, "schema", None)
    return f"{schema}.{table.name}" if schema else str(table.name)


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
        # DBML no admite escapar una comilla doble dentro de un nombre: va como simple,
        # y quien llama deja el nombre original en una nota (N23)
        return f'"{identifier.replace(chr(34), chr(39))}"'
    return identifier


def _note(text: str) -> str:
    """Una nota DBML entre comillas simples, con las simples escapadas."""
    escaped = text.replace("'", "\\'")
    return f"note: '{escaped}'"


# Los únicos tipos de índice que admite DBML; el resto (clustered, gin...) va en la nota
_DBML_INDEX_TYPES = {"btree", "hash"}


def _format_index(idx: Any) -> str:
    """
    Una línea del bloque ``indexes``: ``(col, `expresión`) [type: btree, unique, name:
    '...']``.

    Las expresiones van entre comillas invertidas (A3). DBML no admite escapar una
    comilla invertida dentro de la expresión, así que se quitan las que MySQL usa
    para citar identificadores (``lower(`nombre`)`` → ``lower(nombre)``) y la
    expresión original queda en la nota del índice (N25). Un tipo que DBML no admite
    (``gin``, ``clustered``…) también va en la nota (N21).
    """
    parts = []
    notes = []
    if idx.index_type and idx.index_type.lower() not in _DBML_INDEX_TYPES:
        notes.append(f"tipo en la base: {idx.index_type}")
    for column, is_expression in zip(idx.columns, idx.expressions, strict=True):
        if is_expression:
            parts.append(f"`{column.replace('`', '')}`")
            if "`" in column:
                notes.append(f"expresión en la base: {column}")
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
    if notes:
        attrs.append(_note("; ".join(notes)))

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
        self, schema: Any | None = None, metadata: dict[str, Any] | None = None
    ) -> None:
        """
        Inicializar el formateador con schema y/o metadata.

        Args:
            schema: DatabaseSchema (entidad de dominio principal)
            metadata: Diccionario opcional con metadata adicional (source_system,
                database_info)
        """
        self.schema = schema
        self.metadata = metadata or {}
        # Lo que la base tiene y no se pudo escribir tal cual en el DBML: va comentado
        # o en una nota, y aquí el aviso para el resultado de quien llama (N19–N25)
        self.gaps: list[str] = []
        self._table_names = (
            {_full_name(table) for table in schema.tables} if schema else set()
        )

    def format(self) -> str:
        """
        Generar el contenido DBML a partir del schema de dominio.

        Returns:
            str: Contenido DBML generado

        Raises:
            InvalidSchema: Si no hay schema disponible
        """
        if not self.schema:
            raise InvalidSchema("Se requiere un DatabaseSchema para generar DBML")

        dbml_content = []
        self.gaps = []
        self._table_names = {_full_name(table) for table in self.schema.tables}

        # Comentario de encabezado
        dbml_content.append("// DBML generado por Scavengr")
        dbml_content.append(
            "// Fecha: "
            f"{self.metadata.get('extraction_date', datetime.now().isoformat())}"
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
        dbml_content.append(f"    * {tables_count} Tablas")
        dbml_content.append(f"    * {columns_count} Campos")
        dbml_content.append(f"    * Relaciones: {relationships_count}")
        dbml_content.append(f"    * Índices: {indexes_count}")
        dbml_content.append(
            f"    * Escaneado por Scavengr - {datetime.now().strftime('%Y-%m-%d')}"
        )
        dbml_content.append("  '''")
        dbml_content.append("}")
        dbml_content.append("")

        # Lo que el usuario no pudo ver: el archivo lo dice aunque nadie vea la consola
        # (N30). Cada línea de un aviso va comentada.
        visibility = self.metadata.get("visibility_warnings") or []
        if visibility:
            dbml_content.append(
                "// Avisos de visibilidad: este DBML puede estar incompleto."
            )
            for warning in visibility:
                for line in str(warning).splitlines() or [""]:
                    dbml_content.append(f"//   {line}")
            dbml_content.append("")

        # Lo que la base tiene y esta versión no extrae: listado, nunca callado (N26)
        unextracted = self.metadata.get("unextracted") or []
        if unextracted:
            dbml_content.append("// Objetos de la base que esta versión no extrae:")
            for kind, name in unextracted:
                dbml_content.append(f"//   {kind}: {name}")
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
            if _is_composite(rel) and self._writable(rel)
        ]
        for rel in composite:
            dbml_content.append(self._format_relationship(rel))
        if composite:
            dbml_content.append("")

        # Lo que la base tiene y DBML no admite va comentado, nunca se calla
        dbml_content.extend(self._commented_relationships())
        dbml_content.extend(self._commented_orphans())

        return "\n".join(dbml_content)

    def _writable(self, rel: Any) -> bool:
        """True si la FK se puede escribir como referencia DBML."""
        return (
            not _points_to_itself(rel)
            and rel.from_table in self._table_names
            and rel.to_table in self._table_names
        )

    def _commented_relationships(self) -> list[str]:
        """FK que DBML no puede escribir: hacia sus propias columnas (la base las
        acepta,
        DBML no) o desde/hacia una tabla que no está en este DBML (N19)."""
        to_itself, missing = [], []
        if not self.schema:
            return []
        for rel in self.schema.relationships:
            name = getattr(rel, "constraint_name", None)
            columns = ", ".join(getattr(rel, "columns", None) or [rel.from_column])
            label = f"La FK {name}" if name else "Una FK"
            if _points_to_itself(rel):
                to_itself.append(rel)
                self.gaps.append(
                    f"{label} de {rel.from_table} ({columns}) apunta a sus propias "
                    "columnas. La base la acepta pero DBML no: va comentada al final "
                    "del DBML."
                )
            elif (
                rel.from_table not in self._table_names
                or rel.to_table not in self._table_names
            ):
                missing.append(rel)
                absent = (
                    rel.to_table
                    if rel.to_table not in self._table_names
                    else rel.from_table
                )
                self.gaps.append(
                    f"{label} de {rel.from_table} ({columns}) apunta a {rel.to_table}, "
                    f"pero {absent} no está en la extracción (sin permiso para verla o "
                    "fuera del alcance): va comentada al final del DBML."
                )

        lines: list[str] = []
        if to_itself:
            lines.append(
                "// FK de una columna hacia sí misma: la base las acepta, DBML no "
                '("Two endpoints are the same")'
            )
            lines.extend(
                "// "
                + self._format_relationship(rel, getattr(rel, "constraint_name", None))
                for rel in to_itself
            )
            lines.append("")
        if missing:
            lines.append(
                "// FK desde o hacia tablas que no están en este DBML "
                "(sin permiso para verlas o fuera del alcance):"
            )
            lines.extend(
                "// "
                + self._format_relationship(rel, getattr(rel, "constraint_name", None))
                for rel in missing
            )
            lines.append("")
        return lines

    def _commented_orphans(self) -> list[str]:
        """PK e índices de tablas (o columnas) que no están en este DBML (N20)."""
        lines: list[str] = []
        orphan_pks: dict[str, list[str]] = (
            self.metadata.get("orphan_primary_keys") or {}
        )
        for table_name, columns in orphan_pks.items():
            lines.append(f"// PK de {table_name}: ({', '.join(columns)})")
            self.gaps.append(
                f"La PK de {table_name} ({', '.join(columns)}) es visible, pero esas "
                "columnas no lo son: va comentada al final del DBML."
            )
        for idx in self.schema.indexes if self.schema else []:
            if idx.full_table not in self._table_names:
                lines.append(f"// Índice de {idx.full_table}: {_format_index(idx)}")
                self.gaps.append(
                    f"El índice {idx.name or 'sin nombre'} de {idx.full_table} es "
                    "visible, "
                    "pero la tabla no tiene columnas visibles: va comentado al final "
                    "del DBML."
                )
        if lines:
            lines.insert(
                0, "// PK e índices de tablas o columnas que no están en este DBML:"
            )
            lines.append("")
        return lines

    def _format_table(self, table: Any) -> list[str]:
        """
        Formatear una tabla desde entidad de dominio.

        Args:
            table: Entidad Table del dominio con sus columnas

        Returns:
            List[str]: Líneas DBML de la tabla
        """
        lines = []
        table_name = _full_name(table)
        table_settings = ""
        if '"' in table_name:
            table_settings = f" [{_note(f'nombre en la base: {table_name}')}]"
            self.gaps.append(
                f"La tabla {table_name} tiene comillas dobles en el nombre, "
                "que DBML no "
                f"admite: va como {_escape_table_name(table_name)} "
                "y el nombre original en "
                "su nota."
            )
        lines.append(f"Table {_escape_table_name(table_name)}{table_settings} {{")

        # Obtener foreign keys que apuntan desde esta tabla para agregar refs inline
        table_fks = self._get_table_foreign_keys(table)

        # Columnas
        for col in table.columns:
            # Entre comillas los nombres con mayúsculas, espacios u otros caracteres
            col_name_escaped = _escape_identifier(col.name)

            # Sinónimos de PostgreSQL con espacios a su forma corta (timestamp without
            # time zone -> timestamp); un tipo con espacios que no está en el mapa va
            # entre comillas
            col_type_normalized = _normalize_postgresql_type(col.type)

            col_line = f"  {col_name_escaped} {col_type_normalized}"
            attrs = []
            trailing_comment = ""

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
                    "ref: > "
                    f"{_escape_table_name(ref_table)}."
                    f"{_escape_identifier(ref_column)}"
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

                    if "`" in default_val:
                        # DBML no admite una comilla invertida dentro de una expresión
                        # (N22): el valor va como comentario en la columna
                        trailing_comment = (
                            f" // default en la base: {default_val} "
                            "(DBML no admite ` dentro de una expresión)"
                        )
                        self.gaps.append(
                            f"El valor por defecto de {table_name}.{col.name} "
                            "tiene una "
                            "comilla invertida, que DBML no admite dentro de una "
                            "expresión: va como comentario en su columna."
                        )
                    else:
                        attrs.append(f"default: `{default_val}`")

            # Nota: el nombre original si DBML no lo admite (N23), y la de la columna
            notes = []
            if '"' in col.name:
                notes.append(f"nombre en la base: {col.name}")
                self.gaps.append(
                    f"La columna {table_name}.{col.name} tiene comillas dobles en el "
                    f"nombre, que DBML no admite: va como {col_name_escaped} "
                    "y el nombre "
                    "original en su nota."
                )
            if hasattr(col, "note") and col.note:
                notes.append(str(col.note))
            if notes:
                attrs.append(_note(". ".join(notes)))

            if attrs:
                col_line += f" [{', '.join(attrs)}]"
            lines.append(col_line + trailing_comment)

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

    def _get_table_foreign_keys(self, table: Any) -> dict[str, tuple[Any, Any]]:
        """
        Obtener foreign keys que salen de esta tabla.

        Args:
            table: Entidad Table

        Returns:
            Dict[str, tuple[Any, Any]]: Mapeo de columna_origen -> (tabla_destino,
            columna_destino)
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
                    and self._writable(rel)
                ):
                    fks[rel.from_column] = (rel.to_table, rel.to_column)

        return fks

    def _get_table_indexes(self, table: Any) -> list[Any]:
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

    def _format_relationship(self, rel: Any, name: str | None = None) -> str:
        """
        Formatear relación desde entidad de dominio.

        Args:
            rel: Entidad Relationship del dominio
            name: Nombre de la restricción, si se escribe con nombre (``Ref fk: ...``)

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
            source = (
                f"{from_table}.({', '.join(_escape_identifier(c) for c in columns)})"
            )
            target = (
                f"{to_table}.({', '.join(_escape_identifier(c) for c in ref_columns)})"
            )
        label = f" {_escape_identifier(name)}" if name else ""
        return f"Ref{label}: {source} {rel_type} {target}"

    def save_to_file(self, output_path: str) -> None:
        """
        Generar y guardar el archivo DBML.

        Args:
            output_path: Ruta donde guardar el archivo DBML
        """
        dbml_content = self.format()

        with open(output_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(dbml_content)
