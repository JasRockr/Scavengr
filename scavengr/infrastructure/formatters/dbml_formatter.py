"""scavengr.infrastructure.formatters.dbml_formatter
====================================================

Escritura de DBML directo del catálogo ``scavengr.catalog/v1``.

Vistas, tablas particionadas y particiones van como ``Table`` con una nota, y los
comentarios de tablas y columnas como notas (M2). Lo que DBML no puede representar
va comentado o en una nota, y ``gaps`` lo informa (N19–N25). El escritor es propio
y no de pydbml: pydbml escribe sin sanear lo que DBML no admite y tarda minutos con
un esquema grande (spike del PR 1d); pydbml sí revisa el resultado.

Al final va el catálogo incrustado (PR 1d2): así el DBML vuelve al catálogo sin
perder nada (``scavengr.infrastructure.parsers.read_dbml``).

Author: Json Rivera
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

from scavengr.catalog import (
    UNEXTRACTED_KINDS,
    Catalog,
    ForeignKey,
    Index,
    Table,
)
from scavengr.core import embedded_catalog
from scavengr.core.entities import VIEW_NOTE
from scavengr.utils.exceptions import InvalidSchema

__all__ = ["DBMLCounts", "DBMLFormatter"]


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
    primer punto.
    """
    parts = full_name.split(".", 1)
    return ".".join(
        _escape_identifier(part)
        if not re.match(r"^[A-Za-z_]\w*$", part) or _needs_escaping(part.lower())
        else part
        for part in parts
    )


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


def _escape_quote(text: str) -> str:
    """``'`` como ``\\'``: el único escape de un texto DBML entre comillas simples."""
    return text.replace("'", "\\'")


def _string(text: str) -> tuple[str, bool]:
    """Un texto DBML entre comillas y si hubo que tocarlo.

    Lo que acepta ``@dbml/core`` (spike del 1d): solo ``\\'`` es un escape, así que
    cada ``'`` va como ``\\'`` y una barra invertida queda tal cual. Un texto de
    varias líneas va entre ``'''`` y sin sangría, porque ``@dbml/core`` la conserva
    como parte del texto. Una barra invertida al final escaparía la comilla de
    cierre: va con un espacio después y el segundo valor es True para avisarlo.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    altered = text.endswith("\\")
    if altered:
        text += " "
    escaped = _escape_quote(text)
    if "\n" in text:
        return f"'''{escaped}'''", altered
    return f"'{escaped}'", altered


# Los únicos tipos de índice que admite DBML; el resto (clustered, gin...) va en la nota
_DBML_INDEX_TYPES = {"btree", "hash"}

# Lo que esta versión no extrae, en español y en singular (el catálogo trae el código)
_CODE_LABELS = {code: label for label, code in UNEXTRACTED_KINDS.items()}
# Avisos del catálogo que el DBML dice de otra forma: la lista de no extraídos y las
# FK comentadas al final
_NOT_IN_DBML_HEADER = ("unextracted", "fk_outside_catalog")
# La nota de las tablas que no son tablas comunes (M2)
_KIND_NOTES = {"view": VIEW_NOTE, "partitioned_table": "Tabla particionada"}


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


def _full_name(table: Table) -> str:
    return f"{table.schema_name}.{table.name}"


def _target(fk: ForeignKey) -> str:
    return f"{fk.referred_schema}.{fk.referred_table}"


def _clean_default(default: str) -> str:
    """El valor por defecto en una línea, sin paréntesis externos, y de una
    definición ``CREATE DEFAULT ... AS valor`` de SQL Server, solo el valor."""
    value = re.sub(r"\s+", " ", default.strip())
    value = re.sub(r"^\((.*)\)$", r"\1", value)
    if "create default" in value.lower():
        match = re.search(r"\bas\s+(.+)$", value, re.IGNORECASE)
        if match:
            value = match.group(1).strip()
    return value


@dataclass(frozen=True)
class DBMLCounts:
    """Los recuentos de la cabecera del DBML, con el criterio de la 0.0.5.

    Attributes:
        tables: Tablas escritas, incluidas vistas, tablas particionadas y particiones.
        columns: Columnas de esas tablas.
        relationships: FK del catálogo, también las que van comentadas (siguen en el
            archivo, a la vista).
        indexes: Índices de las tablas escritas, también los comentados; los UNIQUE
            que se escriben como índice por no tener uno propio no cuentan.
    """

    tables: int = 0
    columns: int = 0
    relationships: int = 0
    indexes: int = 0


@dataclass
class _Refs:
    """Las FK del catálogo según cómo van en el DBML; cada una con su tabla."""

    # schema.tabla → columna → FK de una columna, escrita inline
    inline: dict[str, dict[str, ForeignKey]] = field(default_factory=dict)
    composite: list[tuple[str, ForeignKey]] = field(default_factory=list)
    to_itself: list[tuple[str, ForeignKey]] = field(default_factory=list)
    outside: list[tuple[str, ForeignKey]] = field(default_factory=list)
    hidden_columns: list[tuple[str, ForeignKey]] = field(default_factory=list)


class DBMLFormatter:
    """Escribe el DBML de un catálogo ``scavengr.catalog/v1``.

    Tras :meth:`format`, ``gaps`` dice lo que no se pudo escribir tal cual,
    ``visibility_warnings`` los avisos del catálogo que la cabecera lleva
    comentados, ``unextracted`` los objetos que la cabecera lista como no
    extraídos y ``counts`` lo que el DBML escribe.

    Args:
        catalog: El catálogo de la base.
        project_name: Nombre del bloque ``Project`` (el sistema de origen).
        generated_at: Fecha de la cabecera; por defecto, ahora.
        embed_catalog: Si el DBML termina con el catálogo incrustado, para volver a
            él sin pérdida. Sin él, leer el DBML pierde lo que DBML no puede decir.
    """

    def __init__(
        self,
        catalog: Catalog,
        *,
        project_name: str = "Unknown",
        generated_at: datetime | None = None,
        embed_catalog: bool = True,
    ) -> None:
        self.catalog = catalog
        self.project_name = project_name
        self.generated_at = generated_at
        self.embed_catalog = embed_catalog
        # Lo que la base tiene y no se pudo escribir tal cual en el DBML: va comentado
        # o en una nota, y aquí el aviso para el resultado de quien llama (N19–N25)
        self.gaps: list[str] = []
        self.unextracted: list[tuple[str, str]] = []
        self.visibility_warnings: list[str] = []
        self.counts = DBMLCounts()

    # ------------------------------------------------------------------ format

    def format(self) -> str:
        """
        Generar el contenido DBML del catálogo.

        Returns:
            str: Contenido DBML generado

        Raises:
            InvalidSchema: Si no hay catálogo
        """
        if self.catalog is None:
            raise InvalidSchema("Se requiere un catálogo para generar DBML")
        catalog = self.catalog
        self.gaps = []
        self.visibility_warnings = [
            w.message for w in catalog.warnings if w.code not in _NOT_IN_DBML_HEADER
        ]
        self.unextracted = sorted(
            (_CODE_LABELS.get(item.kind, "otro objeto"), item.name)
            for item in catalog.unextracted
        )

        # Solo se escriben las tablas con columnas visibles: DBML no admite una vacía
        written = [table for table in catalog.tables if table.columns]
        self._columns = {
            _full_name(table): {column.name for column in table.columns}
            for table in written
        }
        refs = self._sort_foreign_keys(catalog.tables)
        table_blocks: list[str] = []
        for table in written:
            table_blocks.extend(self._format_table(table, refs.inline))
            table_blocks.append("")
        self.counts = DBMLCounts(
            tables=len(written),
            columns=sum(len(table.columns) for table in written),
            relationships=sum(len(table.foreign_keys) for table in catalog.tables),
            indexes=sum(len(table.indexes) for table in written),
        )

        content = self._header(catalog)
        content.extend(table_blocks)
        # Las FK de una columna van inline (ref: > ...); las compuestas, que DBML no
        # admite inline, van como Ref de nivel superior con sus columnas en orden
        for source, fk in refs.composite:
            content.append(self._format_relationship(source, fk))
        if refs.composite:
            content.append("")
        # Lo que la base tiene y DBML no admite va comentado, nunca se calla
        content.extend(self._commented_relationships(refs))
        content.extend(self._commented_orphans(catalog.tables))
        body = "\n".join(content)
        if self.embed_catalog:
            return embedded_catalog.embed(body, catalog)
        return body

    def save_to_file(self, output_path: str) -> None:
        """
        Generar y guardar el archivo DBML.

        Args:
            output_path: Ruta donde guardar el archivo DBML
        """
        dbml_content = self.format()

        with open(output_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(dbml_content)

    # ------------------------------------------------------------------ cabecera

    def _header(self, catalog: Catalog) -> list[str]:
        generated_at = self.generated_at or datetime.now()
        source = catalog.source
        lines = [
            "// DBML generado por Scavengr",
            f"// Fecha: {generated_at.isoformat()}",
            "",
            f'Project "{self.project_name}" {{',
        ]
        # Un catálogo leído de un DBML puede no traer el motor ni la base
        if source.engine:
            lines.append(f'  database_type: "{source.engine}"')
        lines += [
            "  note: '''",
            f'    # "{source.database}" Base de Datos'
            if source.database
            else "    # Base de Datos",
            f"    * {self.counts.tables} Tablas",
            f"    * {self.counts.columns} Campos",
            f"    * Relaciones: {self.counts.relationships}",
            f"    * Índices: {self.counts.indexes}",
            f"    * Escaneado por Scavengr - {generated_at.strftime('%Y-%m-%d')}",
            "  '''",
            "}",
            "",
        ]
        # Lo que el usuario no pudo ver: el archivo lo dice aunque nadie vea la consola
        # (N30). Cada línea de un aviso va comentada.
        if self.visibility_warnings:
            lines.append("// Avisos de visibilidad: este DBML puede estar incompleto.")
            for warning in self.visibility_warnings:
                lines.extend(f"//   {line}" for line in warning.splitlines() or [""])
            lines.append("")
        # Lo que la base tiene y esta versión no extrae: listado, nunca callado (N26)
        if self.unextracted:
            lines.append("// Objetos de la base que esta versión no extrae:")
            lines.extend(f"//   {kind}: {name}" for kind, name in self.unextracted)
            lines.append("")
        return lines

    # ------------------------------------------------------------------ FK

    def _sort_foreign_keys(self, tables: list[Table]) -> _Refs:
        """Separa las FK que se escriben de las que van comentadas y por qué."""
        refs = _Refs()
        for table in tables:
            source = _full_name(table)
            for fk in table.foreign_keys:
                target = _target(fk)
                if source == target and fk.columns == fk.referred_columns:
                    refs.to_itself.append((source, fk))
                elif source not in self._columns or target not in self._columns:
                    refs.outside.append((source, fk))
                elif (
                    not set(fk.columns) <= self._columns[source]
                    or not set(fk.referred_columns) <= self._columns[target]
                ):
                    refs.hidden_columns.append((source, fk))
                elif len(fk.columns) > 1:
                    refs.composite.append((source, fk))
                else:
                    refs.inline.setdefault(source, {})[fk.columns[0]] = fk
        return refs

    def _format_relationship(self, source: str, fk: ForeignKey) -> str:
        """``Ref nombre: origen > destino``; con paréntesis si es compuesta."""
        from_table = _escape_table_name(source)
        to_table = _escape_table_name(_target(fk))
        if len(fk.columns) == 1:
            origin = f"{from_table}.{_escape_identifier(fk.columns[0])}"
            target = f"{to_table}.{_escape_identifier(fk.referred_columns[0])}"
        else:
            origin = (
                f"{from_table}.({', '.join(_escape_identifier(c) for c in fk.columns)})"
            )
            target = (
                f"{to_table}."
                f"({', '.join(_escape_identifier(c) for c in fk.referred_columns)})"
            )
        return f"Ref: {origin} > {target}"

    def _commented_relationship(self, source: str, fk: ForeignKey) -> str:
        """La FK como la escribiría DBML, con su nombre, para ir comentada."""
        line = self._format_relationship(source, fk)
        if fk.name:
            line = f"Ref {_escape_identifier(fk.name)}:" + line[len("Ref:") :]
        return f"// {line}"

    def _commented_relationships(self, refs: _Refs) -> list[str]:
        """FK que DBML no puede escribir: hacia sus propias columnas (la base las
        acepta, DBML no), desde o hacia una tabla que no está en este DBML (N19) o
        con columnas que el usuario no ve."""
        lines: list[str] = []
        for source, fk in refs.to_itself:
            self.gaps.append(
                f"{self._fk_label(fk)} de {source} ({', '.join(fk.columns)}) apunta a "
                "sus propias columnas. La base la acepta pero DBML no: va comentada "
                "al final del DBML."
            )
        for source, fk in refs.outside:
            target = _target(fk)
            absent = target if target not in self._columns else source
            self.gaps.append(
                f"{self._fk_label(fk)} de {source} ({', '.join(fk.columns)}) apunta a "
                f"{target}, pero {absent} no está en la extracción (sin permiso para "
                "verla o fuera del alcance): va comentada al final del DBML."
            )
        for source, fk in refs.hidden_columns:
            self.gaps.append(
                f"{self._fk_label(fk)} de {source} ({', '.join(fk.columns)}) usa "
                "columnas que no son visibles: va comentada al final del DBML."
            )
        sections = (
            (
                refs.to_itself,
                "// FK de una columna hacia sí misma: la base las acepta, DBML no "
                '("Two endpoints are the same")',
            ),
            (
                refs.outside,
                "// FK desde o hacia tablas que no están en este DBML "
                "(sin permiso para verlas o fuera del alcance):",
            ),
            (refs.hidden_columns, "// FK con columnas que no están en este DBML:"),
        )
        for items, title in sections:
            if items:
                lines.append(title)
                lines.extend(self._commented_relationship(s, fk) for s, fk in items)
                lines.append("")
        return lines

    @staticmethod
    def _fk_label(fk: ForeignKey) -> str:
        return f"La FK {fk.name}" if fk.name else "Una FK"

    # ------------------------------------------------------------------ huérfanos

    def _commented_orphans(self, tables: list[Table]) -> list[str]:
        """Tablas sin columnas visibles, y PK, índices y UNIQUE sobre columnas que no
        están en este DBML (N20)."""
        lines: list[str] = []
        for table in tables:
            name = _full_name(table)
            visible = self._columns.get(name, set())
            if not table.columns:
                lines.append(f"// Tabla {name}: sin columnas visibles")
                self.gaps.append(
                    f"La tabla {name} se ve sin columnas visibles y DBML no admite una "
                    "tabla vacía: va comentada al final del DBML, con su PK y sus "
                    "índices."
                )
            pk = table.primary_key.columns if table.primary_key else []
            hidden_pk = [column for column in pk if column not in visible]
            if hidden_pk:
                lines.append(f"// PK de {name}: ({', '.join(hidden_pk)})")
                if table.columns:
                    self.gaps.append(
                        f"La PK de {name} ({', '.join(hidden_pk)}) es visible, pero "
                        "esas columnas no lo son: va comentada al final del DBML."
                    )
            for index in table.indexes:
                if self._index_visible(index, visible):
                    continue
                lines.append(f"// Índice de {name}: {self._format_index(index, name)}")
                if table.columns:
                    self.gaps.append(
                        f"El índice {index.name or 'sin nombre'} de {name} es visible, "
                        "pero no todas sus columnas: va comentado al final del DBML."
                    )
            for unique in table.unique_constraints:
                if table.columns and set(unique.columns) <= visible:
                    continue
                lines.append(
                    f"// UNIQUE de {name}: "
                    f"({', '.join(_escape_identifier(c) for c in unique.columns)})"
                )
                if table.columns:
                    self.gaps.append(
                        f"La restricción UNIQUE {unique.name or 'sin nombre'} de "
                        f"{name} es visible, pero no todas sus columnas: va comentada "
                        "al final del DBML."
                    )
        if lines:
            lines.insert(
                0, "// PK e índices de tablas o columnas que no están en este DBML:"
            )
            lines.append("")
        return lines

    @staticmethod
    def _index_visible(index: Index, visible: set[str]) -> bool:
        return all(
            element.column is None or element.column in visible
            for element in index.elements
        )

    # ------------------------------------------------------------------ tablas

    def _note(self, text: str, where: str) -> str:
        """``note: '...'``; avisa si hubo que tocar el texto."""
        return f"note: {self._string(text, where)}"

    def _string(self, text: str, where: str) -> str:
        quoted, altered = _string(text)
        if altered:
            self.gaps.append(
                f"La nota de {where} termina en barra invertida, que DBML no admite al "
                "final de un texto: va con un espacio después."
            )
        return quoted

    def _format_index(self, index: Index, table_name: str) -> str:
        """
        Una línea del bloque ``indexes``: ``(col, `expresión`) [type: btree, unique,
        name: '...']``.

        Las expresiones van entre comillas invertidas (A3). DBML no admite escapar una
        comilla invertida dentro de la expresión, así que se quitan las que MySQL usa
        para citar identificadores (``lower(`nombre`)`` → ``lower(nombre)``) y la
        expresión original queda en la nota del índice (N25). Un tipo que DBML no admite
        (``gin``, ``clustered``…) también va en la nota (N21).
        """
        parts = []
        notes = []
        method = index.method.lower() if index.method else None
        if index.method and method not in _DBML_INDEX_TYPES:
            notes.append(f"tipo en la base: {index.method}")
        for element in index.elements:
            if element.expression is not None:
                parts.append(f"`{element.expression.replace('`', '')}`")
                if "`" in element.expression:
                    notes.append(f"expresión en la base: {element.expression}")
            else:
                parts.append(_escape_identifier(str(element.column)))

        attrs = []
        if method in _DBML_INDEX_TYPES:
            attrs.append(f"type: {method}")
        if index.unique:
            attrs.append("unique")
        if index.name:
            attrs.append(f"name: '{_escape_quote(index.name)}'")
        if notes:
            where = f"el índice {index.name or 'sin nombre'} de {table_name}"
            attrs.append(self._note("; ".join(notes), where))

        attr_str = f" [{', '.join(attrs)}]" if attrs else ""
        return f"({', '.join(parts)}){attr_str}"

    def _table_note(self, table: Table, name: str) -> str | None:
        notes = []
        if table.kind in _KIND_NOTES:
            notes.append(_KIND_NOTES[table.kind])
        if table.partition_of:
            notes.append(f"Partición de {table.partition_of}")
        if '"' in name:
            notes.append(f"nombre en la base: {name}")
            self.gaps.append(
                f"La tabla {name} tiene comillas dobles en el nombre, que DBML no "
                f"admite: va como {_escape_table_name(name)} y el nombre original en "
                "su nota."
            )
        if table.comment:
            notes.append(table.comment)
        if not notes:
            return None
        return f"  Note: {self._string(chr(10).join(notes), f'la tabla {name}')}"

    def _format_table(
        self, table: Table, inline: dict[str, dict[str, ForeignKey]]
    ) -> list[str]:
        """Las líneas de una tabla."""
        name = _full_name(table)
        lines = [f"Table {_escape_table_name(name)} {{"]
        pk = set(table.primary_key.columns) if table.primary_key else set()
        table_fks = inline.get(name, {})

        for column in table.columns:
            # Entre comillas los nombres con mayúsculas, espacios u otros caracteres
            column_name = _escape_identifier(column.name)
            # Sinónimos de PostgreSQL con espacios a su forma corta (timestamp without
            # time zone -> timestamp); un tipo con espacios que no está en el mapa va
            # entre comillas
            line = f"  {column_name} {_normalize_postgresql_type(column.type)}"
            attrs = []
            trailing_comment = ""
            if column.name in pk:
                attrs.append("pk")
            if not column.nullable:
                attrs.append("not null")
            fk = table_fks.get(column.name)
            if fk is not None:
                attrs.append(
                    f"ref: > {_escape_table_name(_target(fk))}."
                    f"{_escape_identifier(fk.referred_columns[0])}"
                )
            if column.default is not None:
                default = _clean_default(column.default)
                if default and default.upper() != "NULL":
                    if "`" in default:
                        # DBML no admite una comilla invertida dentro de una expresión
                        # (N22): el valor va como comentario en la columna
                        trailing_comment = (
                            f" // default en la base: {default} "
                            "(DBML no admite ` dentro de una expresión)"
                        )
                        self.gaps.append(
                            f"El valor por defecto de {name}.{column.name} tiene una "
                            "comilla invertida, que DBML no admite dentro de una "
                            "expresión: va como comentario en su columna."
                        )
                    else:
                        attrs.append(f"default: `{default}`")
            # Nota: el nombre original si DBML no lo admite (N23) y el comentario
            notes = []
            if '"' in column.name:
                notes.append(f"nombre en la base: {column.name}")
                self.gaps.append(
                    f"La columna {name}.{column.name} tiene comillas dobles en el "
                    f"nombre, que DBML no admite: va como {column_name} y el nombre "
                    "original en su nota."
                )
            if column.comment:
                notes.append(column.comment)
            if notes:
                attrs.append(
                    self._note("\n".join(notes), f"la columna {name}.{column.name}")
                )
            if attrs:
                line += f" [{', '.join(attrs)}]"
            lines.append(line + trailing_comment)

        indexes = self._table_indexes(table)
        if indexes:
            lines.append("")
            lines.append("  indexes {")
            lines.extend(f"    {index}" for index in indexes)
            lines.append("  }")
        note = self._table_note(table, name)
        if note:
            lines.append("")
            lines.append(note)
        lines.append("}")
        return lines

    def _table_indexes(self, table: Table) -> list[str]:
        """Los índices visibles y los UNIQUE que no tienen un índice propio."""
        name = _full_name(table)
        visible = self._columns[name]
        lines = [
            self._format_index(index, name)
            for index in table.indexes
            if self._index_visible(index, visible)
        ]
        unique_indexes = {
            tuple(element.column for element in index.elements)
            for index in table.indexes
            if index.unique
        }
        for unique in table.unique_constraints:
            if tuple(unique.columns) in unique_indexes or not (
                set(unique.columns) <= visible
            ):
                continue
            attrs = ["unique"]
            if unique.name:
                attrs.append(f"name: '{_escape_quote(unique.name)}'")
            columns = ", ".join(_escape_identifier(c) for c in unique.columns)
            lines.append(f"({columns}) [{', '.join(attrs)}]")
        return lines
