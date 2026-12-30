"""scavengr.infrastructure.parsers.dbml_reader
=============================================

Lectura de un DBML al catálogo ``scavengr.catalog/v2`` (PR 1d2).

- Si el DBML trae el catálogo incrustado de Scavengr y no cambió desde que se
  escribió, el catálogo sale de ahí: exacto y sin pasar por pydbml.
- Si no lo trae (dbdiagram, a mano, la 0.0.5) o el DBML se editó, las tablas se leen
  con pydbml. Lo que el DBML no dice (motor, base, fecha) va ``null``, y lo que el
  catálogo no puede representar (enums, relaciones muchos a muchos, acciones de las
  FK…) se avisa con el código ``from_dbml``. Nada se inventa ni se descarta en
  silencio.
- Un DBML que pydbml rechaza da :class:`InvalidDBML` con la línea y la columna.
"""

import builtins
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import ValidationError

import scavengr
from scavengr.catalog import (
    Catalog,
    CatalogWarning,
    Column,
    ForeignKey,
    Generator,
    Index,
    IndexElement,
    PrimaryKey,
    Source,
    Table,
    Unextracted,
    UniqueConstraint,
)
from scavengr.core import embedded_catalog
from scavengr.infrastructure.parsers.dbml_syntax import parse_dbml
from scavengr.utils import input_limits
from scavengr.utils.exceptions import FileNotFoundError, InvalidDBML

__all__ = ["is_origin_note", "read_dbml", "read_dbml_file"]

# database_type del DBML (en minúsculas) → motor del catálogo
_ENGINES: dict[str, Literal["postgresql", "mysql", "mssql"]] = {
    "postgresql": "postgresql",
    "postgres": "postgresql",
    "mysql": "mysql",
    "mariadb": "mysql",
    "mssql": "mssql",
    "sql server": "mssql",
    "sqlserver": "mssql",
}

# Lo que el catálogo no representa, en singular y en plural, en el orden del aviso
_DROPPED = {
    "many_to_many": ("relación muchos a muchos", "relaciones muchos a muchos"),
    "action": ("acción de FK (delete/update)", "acciones de FK (delete/update)"),
    "enum": ("enum", "enums"),
    "table_group": ("TableGroup", "TableGroups"),
    "sticky_note": ("nota libre", "notas libres"),
    "increment": ("columna con increment", "columnas con increment"),
    "index_note": ("nota de índice", "notas de índice"),
}

_EDITED = (
    "El DBML cambió después de que Scavengr lo escribiera: las tablas se leen del "
    "DBML y pierden lo que DBML no puede decir (la grafía de los tipos, los nombres "
    "de PK y FK, lo que va comentado, si una tabla es una vista o una partición). El "
    "origen, los avisos y lo no extraído salen del catálogo incrustado."
)


def read_dbml(text: str) -> Catalog:
    """Lee un DBML al catálogo.

    Args:
        text: El contenido del DBML.

    Returns:
        Catalog: El catálogo; sus avisos ``from_dbml`` dicen lo que el DBML no trae.

    Raises:
        InvalidDBML: Si el DBML está vacío o pydbml lo rechaza (con línea y columna).
    """
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise InvalidDBML("El DBML está vacío.")
    found = embedded_catalog.find(text)
    if found is not None and found.unchanged and found.catalog is not None:
        return found.catalog

    parsed = _parse(text)
    tables, dropped = _tables(parsed)
    if found is not None and found.catalog is not None:
        # Editado: las tablas, del DBML; lo que describe la base, del bloque
        embedded = found.catalog
        source = embedded.source
        extracted_at = embedded.extracted_at
        unextracted: list[Unextracted] = list(embedded.unextracted)
        warnings = [
            *embedded.warnings,
            CatalogWarning(code="from_dbml", message=_EDITED),
        ]
    else:
        declared = _declared_engine(parsed)
        engine = _ENGINES.get(declared.strip().lower()) if declared else None
        source = Source(engine=engine, database=None)
        extracted_at = None
        unextracted = []
        problem = found.problem if found is not None else None
        warnings = [_origin_warning(declared, engine, problem)]
    dropped_warning = _dropped_warning(dropped)
    if dropped_warning:
        warnings.append(dropped_warning)
    try:
        return Catalog(
            generator=Generator(version=scavengr.__version__),
            source=source,
            extracted_at=extracted_at,
            tables=tables,
            unextracted=unextracted,
            warnings=warnings,
        )
    except ValidationError as e:
        problems = "; ".join(str(err["msg"]) for err in e.errors())
        raise InvalidDBML(
            f"El DBML no se puede representar como catálogo: {problems}. Revísalo con "
            "`scavengr validate`."
        ) from e


def read_dbml_file(path: str, *, max_bytes: int | None = None) -> Catalog:
    """Lee un archivo DBML al catálogo.

    Args:
        path: Ruta del archivo, en UTF-8.
        max_bytes: Tamaño máximo que se lee. Por defecto,
            :data:`~scavengr.utils.input_limits.MAX_DBML_BYTES` (32 MiB).

    Returns:
        Catalog: El catálogo (ver :func:`read_dbml`).

    Raises:
        FileNotFoundError: Si el archivo no existe.
        InputTooLarge: Si pesa más que ``max_bytes``.
        InvalidDBML: Si no está en UTF-8, está vacío o pydbml lo rechaza.
    """
    try:
        text = input_limits.read_dbml(path, max_bytes=max_bytes, encoding="utf-8")
    except builtins.FileNotFoundError as e:
        raise FileNotFoundError(path, "archivo DBML") from e
    except UnicodeDecodeError as e:
        raise InvalidDBML(
            f"El DBML {path} no está en UTF-8 (byte {e.start}): guárdalo en UTF-8."
        ) from e
    return read_dbml(text)


# ---------------------------------------------------------------------- pydbml


def _parse(text: str) -> Any:
    parsed, problem = parse_dbml(text)
    if problem is None:
        return parsed
    where = ""
    if problem.line is not None:
        where = f" (línea {problem.line}"
        where += f", columna {problem.column})" if problem.column else ")"
    raise InvalidDBML(
        f"El DBML no es válido{where}: {problem.message}. Revísalo con "
        "`scavengr validate`."
    )


def _declared_engine(parsed: Any) -> str | None:
    project = parsed.project
    if project is None:
        return None
    declared = project.items.get("database_type")
    return str(declared) if declared else None


def _full_name(table: Any) -> str:
    return f"{table.schema}.{table.name}"


def _endpoint(table: Any, columns: list[Any]) -> str:
    names = [column.name for column in columns]
    inner = names[0] if len(names) == 1 else f"({', '.join(names)})"
    return f"{_full_name(table)}.{inner}"


def _type(column: Any) -> str:
    from pydbml.classes import Enum

    if isinstance(column.type, Enum):
        return f"{column.type.schema}.{column.type.name}"
    return str(column.type)


def _default(value: Any) -> str | None:
    """El valor por defecto como texto SQL: el catálogo guarda el del motor."""
    from pydbml.classes import Expression

    if value is None:
        return None
    if isinstance(value, Expression):
        return str(value.text)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    text = str(value)
    # pydbml lee `default: null` como el texto NULL
    if text == "NULL":
        return None
    return "'" + text.replace("'", "''") + "'"


def _text(note: Any) -> str | None:
    return str(note.text) if note is not None and note.text else None


def _foreign_keys(
    parsed: Any, dropped: dict[str, list[str]]
) -> dict[tuple[str, str], list[ForeignKey]]:
    """Las FK de cada tabla, en el orden del DBML."""
    by_table: dict[tuple[str, str], list[ForeignKey]] = {}
    for ref in parsed.refs:
        first = (ref.table1, ref.col1)
        second = (ref.table2, ref.col2)
        if ref.type == "<>":
            dropped["many_to_many"].append(
                f"{_endpoint(*first)} <> {_endpoint(*second)}"
            )
            continue
        # `a > b` y `a - b`: FK de a hacia b; `a < b`: de b hacia a
        source, target = (second, first) if ref.type == "<" else (first, second)
        actions = [
            f"{kind}: {action}"
            for kind, action in (("delete", ref.on_delete), ("update", ref.on_update))
            if action
        ]
        if actions:
            dropped["action"].append(
                f"{_endpoint(*source)} > {_endpoint(*target)} [{', '.join(actions)}]"
            )
        table, columns = source
        referred, referred_columns = target
        by_table.setdefault((table.schema, table.name), []).append(
            ForeignKey(
                name=ref.name or None,
                columns=[column.name for column in columns],
                referred_schema=referred.schema,
                referred_table=referred.name,
                referred_columns=[column.name for column in referred_columns],
            )
        )
    return by_table


def _elements(index: Any) -> list[IndexElement]:
    from pydbml.classes import Expression

    return [
        IndexElement(expression=str(subject.text))
        if isinstance(subject, Expression)
        else IndexElement(column=str(getattr(subject, "name", subject)))
        for subject in index.subjects
    ]


def _table(
    table: Any, foreign_keys: list[ForeignKey], dropped: dict[str, list[str]]
) -> Table:
    name = _full_name(table)
    pk_index = next((index for index in table.indexes if index.pk), None)
    primary_key: PrimaryKey | None
    if pk_index is not None:
        pk_columns = [str(getattr(s, "name", s)) for s in pk_index.subjects]
        primary_key = PrimaryKey(name=pk_index.name or None, columns=pk_columns)
    else:
        pk_columns = [column.name for column in table.columns if column.pk]
        primary_key = PrimaryKey(columns=pk_columns) if pk_columns else None

    columns = []
    for position, column in enumerate(table.columns, start=1):
        if column.autoinc:
            dropped["increment"].append(f"{name}.{column.name} (increment)")
        columns.append(
            Column(
                name=column.name,
                position=position,
                type=_type(column),
                # Una columna de la PK no admite NULL en ningún motor
                nullable=not (column.not_null or column.name in pk_columns),
                default=_default(column.default),
                comment=_text(column.note),
            )
        )

    indexes = []
    for index in table.indexes:
        if index.pk:
            continue
        if _text(index.note):
            dropped["index_note"].append(
                f"nota del índice {index.name or 'sin nombre'} de {name}"
            )
        indexes.append(
            Index(
                name=index.name or None,
                unique=bool(index.unique),
                method=str(index.type).lower() if index.type else None,
                elements=_elements(index),
            )
        )

    return Table(
        schema_name=table.schema,
        name=table.name,
        comment=_text(table.note),
        columns=columns,
        primary_key=primary_key,
        foreign_keys=foreign_keys,
        unique_constraints=[
            UniqueConstraint(columns=[column.name])
            for column in table.columns
            if column.unique
        ],
        indexes=indexes,
    )


def _tables(parsed: Any) -> tuple[list[Table], dict[str, list[str]]]:
    dropped: dict[str, list[str]] = {kind: [] for kind in _DROPPED}
    foreign_keys = _foreign_keys(parsed, dropped)
    try:
        tables = [
            _table(table, foreign_keys.get((table.schema, table.name), []), dropped)
            for table in parsed.tables
        ]
    except ValidationError as e:
        problems = "; ".join(str(err["msg"]) for err in e.errors())
        raise InvalidDBML(
            f"El DBML no se puede representar como catálogo: {problems}. Revísalo "
            "con `scavengr validate`."
        ) from e
    dropped["enum"] = [f"enum {e.schema}.{e.name}" for e in parsed.enums]
    dropped["table_group"] = [f"TableGroup {g.name}" for g in parsed.table_groups]
    dropped["sticky_note"] = [f"nota {n.name}" for n in parsed.sticky_notes]
    return tables, dropped


# ---------------------------------------------------------------------- avisos


_ORIGIN_NOTE = "El catálogo viene de un DBML sin el catálogo de Scavengr"


def is_origin_note(warning: CatalogWarning) -> bool:
    """True si el aviso solo dice que el DBML no trae motor, base ni fecha.

    Esos datos no cambian el diccionario ni el informe, así que ``dictionary`` y
    ``report`` no lo repiten. Si además el bloque incrustado estaba dañado, el aviso
    empieza por eso y no es solo la nota de origen.
    """
    return warning.code == "from_dbml" and warning.message.startswith(_ORIGIN_NOTE)


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} ni {parts[-1]}"


def _origin_warning(
    declared: str | None, engine: str | None, problem: str | None
) -> CatalogWarning:
    missing = []
    if engine is None:
        missing.append(
            f"el motor (database_type '{declared}' no es uno que Scavengr escanee)"
            if declared
            else "el motor (no declara database_type)"
        )
    missing += ["la base", "la fecha de extracción"]
    message = f"{_ORIGIN_NOTE}: no trae {_join(missing)}, que van como null."
    if problem:
        message = (
            f"El catálogo incrustado no se pudo leer ({problem}): las tablas se leen "
            f"del DBML. {message}"
        )
    return CatalogWarning(code="from_dbml", message=message)


_SHOWN = 10


def _shown_name(kind: str, item: str) -> str:
    """El objeto sin lo que ya dice el recuento del mensaje: ``enum s.estado`` →
    ``s.estado``, ``t.id (increment)`` → ``t.id``, ``nota del índice i de t`` → ``i
    de t``."""
    if kind in ("enum", "table_group", "sticky_note"):
        return item.split(" ", 1)[-1]
    if kind == "increment":
        return item.removesuffix(" (increment)")
    if kind == "index_note":
        return item.removeprefix("nota del índice ")
    return item


def _summary(dropped: dict[str, list[str]]) -> Iterable[str]:
    """``1 enum (s.estado), 2 TableGroups (a, b)``: cuántos de cada tipo y cuáles,
    hasta 10 por tipo."""
    for kind, (singular, plural) in _DROPPED.items():
        items = dropped[kind]
        if not items:
            continue
        names = [_shown_name(kind, item) for item in items]
        shown = ", ".join(names[:_SHOWN])
        if len(names) > _SHOWN:
            shown += f" y {len(names) - _SHOWN} más"
        yield f"{len(items)} {singular if len(items) == 1 else plural} ({shown})"


def _dropped_warning(dropped: dict[str, list[str]]) -> CatalogWarning | None:
    summary = list(_summary(dropped))
    if not summary:
        return None
    return CatalogWarning(
        code="from_dbml",
        message=(
            "El DBML tiene elementos que el catálogo no representa y no van en él: "
            f"{', '.join(summary)}."
        ),
        objects=[item for kind in _DROPPED for item in dropped[kind]],
    )
