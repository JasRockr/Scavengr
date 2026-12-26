"""
Lector de archivos DBML: tablas, columnas, índices y referencias, a las entidades del
dominio. Es tolerante a propósito (lee lo que puede); la validez del archivo la revisa
``dbml_syntax`` con la gramática completa. Lo que no lee (``Enum``, ``TableGroup``…)
lo avisa en ``warnings``.

Author: Json Rivera
"""

import os
import re
from typing import Any

from scavengr.core.entities import Column, Relationship, Table
from scavengr.utils import input_limits
from scavengr.utils.exceptions import FileNotFoundError, InputTooLarge, InvalidDBML

# Un identificador DBML: palabra o texto entre comillas dobles
_IDENT = r'(?:"[^"]+"|[\w]+)'
# Extremo de una Ref: schema.tabla.columna, tabla.columna o schema.tabla.(a, b)
_ENDPOINT = rf"(?:{_IDENT}\.)+(?:{_IDENT}|\([^)]*\))"
_REF_LINE = re.compile(
    rf"^\s*Ref(?:\s+{_IDENT})?\s*:\s*(?P<source>{_ENDPOINT})\s*(?P<type><>|[<>-])\s*"
    rf"(?P<target>{_ENDPOINT})",
    re.MULTILINE | re.IGNORECASE,
)
# Formato largo: Ref nombre { origen > destino } (N24)
_REF_BLOCK = re.compile(
    rf"^\s*Ref(?:\s+{_IDENT})?\s*\{{\s*(?P<source>{_ENDPOINT})\s*(?P<type><>|[<>-])\s*"
    rf"(?P<target>{_ENDPOINT})",
    re.MULTILINE | re.IGNORECASE,
)
# Bloques de DBML que Scavengr no lee: se avisan con su nombre (N24)
_UNREAD_BLOCKS = re.compile(
    rf"(?im)^[ \t]*(?P<kind>Enum|TableGroup|Note|Records)[ \t]+"
    rf"(?P<name>{_IDENT}(?:\.{_IDENT})*)?[^\n{{]*\{{"
)


# El elemento Note de una tabla, de una línea o entre '''
_TABLE_NOTE_START = re.compile(r"(?im)^[ \t]*Note[ \t]*:")
_TABLE_NOTE = re.compile(
    r"(?ims)^[ \t]*Note[ \t]*:[ \t]*('''.*?(?<!\\)'''|'(?:\\.|[^'\\\n])*')"
)


def _setting_value(attr: str, key: str) -> str | None:
    """El valor de ``key: valor`` sin sus comillas, o None si el atributo es otro."""
    match = re.match(rf"(?is)\s*{key}\s*:\s*(.*)$", attr)
    if not match:
        return None
    value = match.group(1).strip()
    if value.startswith("'''") and value.endswith("'''") and len(value) >= 6:
        # Dentro de ''' el escritor también escapa cada ' (como \\'): se deshace
        return value[3:-3].strip().replace("\\'", "'")
    if len(value) >= 2 and value[0] == value[-1] == "`":
        return value[1:-1]
    if key == "note" and len(value) >= 2 and value[0] == value[-1] in "'\"":
        return value[1:-1].replace("\\" + value[0], value[0])
    return value


def _unquote(identifier: str) -> str:
    identifier = identifier.strip()
    if len(identifier) >= 2 and identifier[0] == identifier[-1] == '"':
        return identifier[1:-1]
    return identifier


def _split_endpoint(endpoint: str) -> tuple[str, list[str]]:
    """``ventas.items.(a, b)`` -> (``ventas.items``, [a, b]); ``t.c`` -> (``t``,
    [c])."""
    endpoint = endpoint.strip()
    if endpoint.endswith(")") and ".(" in endpoint:
        table_part, cols_part = endpoint.rsplit(".(", 1)
        columns = [_unquote(c) for c in cols_part[:-1].split(",") if c.strip()]
    else:
        parts = re.findall(_IDENT, endpoint)
        table_part, columns = (
            ".".join(parts[:-1]),
            [_unquote(parts[-1])] if parts else [],
        )
    table = ".".join(_unquote(part) for part in re.findall(_IDENT, table_part))
    return table, columns


# Carácter que reemplaza el contenido de cadenas y comentarios en el texto enmascarado
_MASK = "\x00"


def _mask(text: str) -> str:
    """
    Copia de ``text`` del mismo largo con el interior de cadenas y comentarios tapado.

    Las comillas de apertura y cierre se conservan; lo de adentro (también los saltos
    de línea de una nota ``'''…'''``) pasa a ser ``\\x00``, y los comentarios ``//`` y
    ``/* */`` enteros también. Así las llaves, corchetes, comas y saltos de línea que
    quedan visibles son los de la estructura, nunca los de una nota o un default.
    """
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        if text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end == -1 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end == -1 else end + 2
        elif text.startswith("'''", i):
            close = text.find("'''", i + 3)
            close = n - 3 if close == -1 else close
            for j in range(i + 3, close):
                out[j] = _MASK
            i = close + 3
            continue
        elif text[i] in "'\"`":
            quote, j = text[i], i + 1
            while j < n and text[j] != quote:
                j += 2 if text[j] == "\\" and quote != "`" else 1
            for k in range(i + 1, min(j, n)):
                out[k] = _MASK
            i = j + 1
            continue
        else:
            i += 1
            continue
        for j in range(i, end):
            out[j] = _MASK
        i = end
    return "".join(out)


def _closing(masked: str, start: int, open_char: str, close_char: str) -> int:
    """Posición del cierre que corresponde a la apertura en ``start``; -1 si no hay."""
    depth = 0
    for pos in range(start, len(masked)):
        if masked[pos] == open_char:
            depth += 1
        elif masked[pos] == close_char:
            depth -= 1
            if depth == 0:
                return pos
    return -1


def _split_top_level(text: str, masked: str, sep: str = ",") -> list[str]:
    """Parte ``text`` por ``sep`` fuera de cadenas, paréntesis y corchetes."""
    parts, depth, last = [], 0, 0
    for pos, char in enumerate(masked):
        if char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
        elif char == sep and depth == 0:
            parts.append(text[last:pos])
            last = pos + 1
    parts.append(text[last:])
    return [part.strip() for part in parts if part.strip()]


# Nombre de una tabla: identificadores separados por puntos
_QUALIFIED = re.compile(rf"\s*({_IDENT}(?:\s*\.\s*{_IDENT})*)")
# Comienzo de una definición de tabla (en el texto enmascarado)
_TABLE_START = re.compile(r"(?im)^[ \t]*Table[ \t]+")


def _iter_tables(content: str) -> list[tuple[str, str, str]]:
    """
    Las tablas del DBML: (nombre, cuerpo, cuerpo enmascarado).

    El nombre une con puntos sus partes sin comillas (``dbo."Order Details"`` ->
    ``dbo.Order Details``). El cuerpo va hasta la llave que cierra la tabla, saltando
    los bloques anidados (``indexes { }``, ``Note { }``) y las llaves dentro de cadenas.
    """
    masked = _mask(content)
    tables = []
    for match in _TABLE_START.finditer(masked):
        open_pos = masked.find("{", match.end())
        name_match = _QUALIFIED.match(content, match.end())
        if open_pos == -1 or not name_match:
            continue
        close_pos = _closing(masked, open_pos, "{", "}")
        if close_pos == -1:
            continue
        name = ".".join(
            _unquote(part) for part in re.findall(_IDENT, name_match.group(1))
        )
        tables.append(
            (name, content[open_pos + 1 : close_pos], masked[open_pos + 1 : close_pos])
        )
    return tables


def _logical_lines(body: str, masked: str) -> list[tuple[str, str]]:
    """Líneas del cuerpo (texto, enmascarado); una nota ``'''…'''`` cuenta como una
    sola."""
    lines, last = [], 0
    for pos, char in enumerate(masked + "\n"):
        if char == "\n":
            lines.append((body[last:pos], masked[last:pos]))
            last = pos + 1
    return lines


def _read_column(line: str, masked: str) -> tuple[str, str, list[str]] | None:
    """
    Separa la definición de una columna: (nombre, tipo, atributos).

    ``"FechaNacimiento" date``, ``u "int(10) unsigned" [not null]``,
    ``tags text[] [note: 'a, b']``. Devuelve None si la línea no es una columna
    (``Note: '…'``, una línea vacía o un comentario).
    """
    name_match = re.match(r'\s*("[^"]*"|[^\s\[\]":\x00]+)(?=\s)', masked)
    if not name_match:
        return None
    name = _unquote(line[name_match.start(1) : name_match.end(1)])
    pos = name_match.end()
    while pos < len(masked) and masked[pos].isspace():
        pos += 1
    if pos >= len(masked) or masked[pos] in "[:{":
        return None

    # Tipo: entre comillas, o hasta un espacio o `[` fuera de paréntesis; `[]` es
    # arreglo
    start, depth = pos, 0
    if masked[pos] == '"':
        pos = masked.index('"', pos + 1) + 1
        data_type = line[start + 1 : pos - 1]
    else:
        while pos < len(masked):
            char = masked[pos]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif depth == 0 and (char.isspace() or char == "["):
                if masked.startswith("[]", pos):
                    pos += 2
                    continue
                break
            pos += 1
        data_type = line[start:pos].strip()

    rest = masked[pos:].lstrip()
    attributes: list[str] = []
    if rest.startswith("["):
        open_pos = masked.index("[", pos)
        close_pos = _closing(masked, open_pos, "[", "]")
        if close_pos != -1:
            attributes = _split_top_level(
                line[open_pos + 1 : close_pos], masked[open_pos + 1 : close_pos]
            )
    return name, data_type, attributes


# Lo que sigue a los elementos de un índice: atributos opcionales y un comentario `//`
_INDEX_TAIL = r"\s*(?:\[(.*)\])?\s*(?://.*)?$"


def _split_index_line(line: str) -> tuple[list[tuple[str, bool]], str] | None:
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

    items: list[tuple[str, bool]] = []
    current = ""
    quote: str | None = None
    is_expression = False
    for pos in range(1, len(line)):
        char = line[pos]
        if quote:
            if char == quote:
                quote = None
            else:
                current += char
            continue
        if char in '`"':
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
        self.tables: dict[str, Any] = {}
        self.relationships: list[Any] = []
        self.indexes: list[Any] = []
        # Los nombres de tabla en orden, con repetidos: `tables` guarda solo la última
        self.table_names: list[str] = []
        # Lo que el DBML trae y Scavengr no lee (N24)
        self.warnings: list[str] = []

    def parse(self) -> dict[str, Any]:
        """
        Parsea el archivo DBML y devuelve un diccionario con la estructura del esquema.

        Returns:
            Dict[str, Any]: Estructura del esquema de la base de datos

        Raises:
            FileNotFoundError: Si el archivo DBML no existe
            InputTooLarge: Si pesa más de ``input_limits.MAX_DBML_BYTES``
            InvalidDBML: Si el archivo está vacío o no se puede leer (la causa, en
                ``__cause__``)
        """
        if not os.path.exists(self.dbml_file_path):
            raise FileNotFoundError(self.dbml_file_path, "Archivo DBML")

        try:
            dbml_content = input_limits.read_dbml(
                self.dbml_file_path, encoding="utf-8-sig"
            )

            if not dbml_content.strip():
                raise InvalidDBML(f"El archivo DBML está vacío: {self.dbml_file_path}")

            # Parsear tablas
            self._parse_tables(dbml_content)

            # Parsear relaciones
            self._parse_relationships(dbml_content)

            # Avisar de los bloques que no se leen
            self._warn_unread_blocks(dbml_content)

            # Identificar tablas maestras basadas en relaciones
            self._identify_master_tables()

            # Convertir a lista de objetos Table para compatibilidad
            tables_list = list(self.tables.values())

            # El resultado: lo que leen dictionary, report y validate
            schema = {
                "tables": tables_list,
                "relationships": self.relationships,
                "table_names": self.table_names,
                "warnings": self.warnings,
            }

            return schema
        except (InvalidDBML, InputTooLarge):
            raise
        except Exception as e:
            raise InvalidDBML(f"Error al parsear el archivo DBML: {e}") from e

    def _parse_tables(self, content: str) -> None:
        """
        Parsea las definiciones de tablas con mejor manejo de atributos.

        Args:
            content: Contenido del archivo DBML
        """
        for table_name, body, masked in _iter_tables(content):
            table = Table(name=table_name)
            column_lines, index_lines = self._split_body(body, masked)
            table.columns = self._parse_columns(column_lines, table_name)
            table.indexes = self._parse_indexes(index_lines, table_name)
            table.note = self._parse_table_note(body, masked)
            self.table_names.append(table_name)
            self.tables[table_name] = table

    @staticmethod
    def _split_body(body: str, masked: str) -> tuple[list[tuple[str, str]], list[str]]:
        """
        Separa el cuerpo de una tabla en líneas de columnas y líneas del bloque
        ``indexes``.

        Los demás bloques anidados (``Note { }``, ``checks { }``) se saltan.

        Returns:
            Tuple: (líneas de columnas como (texto, enmascarado), líneas de índices).
        """
        column_lines: list[tuple[str, str]] = []
        index_lines: list[str] = []
        depth, in_indexes = 0, False
        for line, masked_line in _logical_lines(body, masked):
            opens, closes = masked_line.count("{"), masked_line.count("}")
            if depth == 0 and opens:
                in_indexes = re.match(r"\s*indexes\s*\{", masked_line, re.I) is not None
            elif depth == 0:
                column_lines.append((line, masked_line))
            elif in_indexes and depth == 1 and not closes:
                index_lines.append(line.strip())
            depth += opens - closes
        return column_lines, index_lines

    def _parse_columns(
        self, lines: list[tuple[str, str]], table_name: str
    ) -> list[Column]:
        """
        Lee las columnas de la tabla, con nombres y tipos entre comillas (C4).

        Args:
            lines: Líneas de columnas (texto, enmascarado), sin los bloques anidados.
            table_name: Nombre de la tabla, para las referencias a sí misma.

        Returns:
            List[Column]: Lista de columnas de la tabla
        """
        columns = []
        for line, masked in lines:
            parsed = _read_column(line, masked)
            if not parsed:
                continue
            name, data_type, attributes = parsed
            settings = [attr.lower() for attr in attributes]

            # Referencia inline: [ref: > schema.tabla.columna]
            ref_table, ref_column = None, None
            for attr in attributes:
                ref_match = re.match(r"(?is)ref\s*:\s*(?:<>|[<>-])?\s*(.+)$", attr)
                if ref_match:
                    target_table, target_columns = _split_endpoint(ref_match.group(1))
                    if target_columns:
                        ref_table = target_table or table_name
                        ref_column = target_columns[0]

            columns.append(
                Column(
                    name=name,
                    type=data_type,
                    is_pk="pk" in settings or "primary key" in settings,
                    is_nullable="not null" not in settings,
                    default=next(
                        (
                            v
                            for v in (_setting_value(a, "default") for a in attributes)
                            if v is not None
                        ),
                        None,
                    ),
                    note=next(
                        (
                            v
                            for v in (_setting_value(a, "note") for a in attributes)
                            if v is not None
                        ),
                        None,
                    ),
                    ref_table=ref_table,
                    ref_column=ref_column,
                    attributes=attributes,  # los atributos tal como vienen en el DBML
                )
            )

        return columns

    def _parse_indexes(self, lines: list[str], table_name: str) -> list[Any]:
        """
        Lee las líneas del bloque ``indexes`` de una tabla.

        Args:
            lines: Líneas del bloque, sin la apertura ni el cierre.
            table_name: Nombre de la tabla

        Returns:
            List[Any]: Lista de objetos Index
        """
        from scavengr.core.entities import Index

        indexes = []
        for line in lines:
            if line and not line.startswith("//"):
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

                        # `unique` como atributo, no dentro del nombre (name:
                        # 'unique_x')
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

    @staticmethod
    def _parse_table_note(table_content: str, masked: str) -> str | None:
        """
        La nota de la tabla: el elemento ``Note: '...'`` (o ``'''...'''``) de su
        cuerpo, sin comillas ni escapes. Un comentario ``//`` no es una nota.

        Args:
            table_content: Contenido de la definición de la tabla
            masked: El mismo contenido con cadenas y comentarios tapados: el
                ``Note:`` se busca ahí, para no tomar uno escrito dentro de otra nota

        Returns:
            Optional[str]: La nota, o None si la tabla no tiene
        """
        start = _TABLE_NOTE_START.search(masked)
        if not start:
            return None
        match = _TABLE_NOTE.match(table_content, start.start())
        return _setting_value(f"note: {match.group(1)}", "note") if match else None

    def _parse_relationships(self, content: str) -> None:
        """
        Parsea las llaves foráneas del DBML: las líneas ``Ref:`` de nivel superior,
        simples o compuestas (``Ref: s.t.(a, b) > s.u.(c, d)``), y las ``ref:`` que
        cada columna trae inline. Una FK que aparece de las dos formas se cuenta una
        vez.

        Args:
            content: Contenido del archivo DBML
        """
        masked = _mask(content)
        matches = list(_REF_LINE.finditer(content)) + list(_REF_BLOCK.finditer(content))
        for match in matches:
            # Una línea `Ref:` dentro de una nota no es una referencia
            if masked[match.start("source")] == _MASK:
                continue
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

    def _warn_unread_blocks(self, content: str) -> None:
        """Avisa de los bloques del DBML que Scavengr no lee (Enum, TableGroup...)."""
        masked = _mask(content)
        found: dict[str, list[str]] = {}
        for match in _UNREAD_BLOCKS.finditer(content):
            if masked[match.start("kind")] == _MASK:
                continue
            name = match.group("name")
            found.setdefault(match.group("kind"), []).append(
                ".".join(_unquote(p) for p in re.findall(_IDENT, name))
                if name
                else "sin nombre"
            )
        if found:
            parts = [
                f"{len(names)} {kind} ({', '.join(names)})"
                for kind, names in found.items()
            ]
            self.warnings.append(
                f"El DBML tiene bloques que Scavengr no lee: {', '.join(parts)}."
            )

    def _add_relationship(self, rel: Relationship) -> None:
        """Agrega la relación si no hay otra con el mismo origen (tabla y columnas)."""
        for existing in self.relationships:
            if (
                existing.from_table == rel.from_table
                and existing.columns == rel.columns
            ):
                return
        self.relationships.append(rel)

    def _identify_master_tables(self) -> None:
        """Marca como maestras las tablas que son destino de alguna referencia."""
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
