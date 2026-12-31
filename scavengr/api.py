"""La fachada de Scavengr: ``import scavengr as sg`` (PR 1f).

>>> import scavengr as sg
>>> catalogo = sg.scan(env_file="lector.env")  # doctest: +SKIP
>>> sg.export(catalogo, "esquema.dbml")  # doctest: +SKIP
>>> sg.dictionary(catalogo, "diccionario.xlsx")  # doctest: +SKIP
>>> sg.report(catalogo, "informe.json")  # doctest: +SKIP
>>> otro = sg.load("esquema.dbml")  # doctest: +SKIP

Cada función hace un paso de la CLI y lanza un :class:`~scavengr.utils.exceptions.
ScavengrError` tipado si no puede; lo que sale bien pero incompleto va en los avisos
del resultado (``catalog.warnings``, ``ExportResult.warnings``…). Los riesgos de la
conexión se avisan con :class:`~scavengr.utils.exceptions.ScavengrSecurityWarning`.

Las dependencias pesadas (pydantic, SQLAlchemy, pydbml, openpyxl) se cargan al
llamar, no al importar.
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scavengr.utils.exceptions import (
    InvalidFormatError,
    NotWritable,
    ScavengrSecurityWarning,
)

if TYPE_CHECKING:
    from sqlalchemy import Engine
    from sqlalchemy.engine import URL

    from scavengr.application.dictionary import DictionaryResult
    from scavengr.application.export import ExportResult
    from scavengr.application.report import ReportResult
    from scavengr.catalog import Catalog
    from scavengr.rules import RuleSet
    from scavengr.sampling import SampleOptions

    # Reglas de clasificación: un RuleSet, un archivo o varios
    Rules = RuleSet | str | os.PathLike[str] | Iterable[str | os.PathLike[str]]

__all__ = ["dictionary", "export", "load", "report", "scan"]

# Los motores donde Scavengr abre la sesión en solo lectura (SQL Server no la tiene)
_READ_ONLY_ENGINES = ("postgresql", "mysql", "mariadb")
_EXPORT_FORMATS = (".dbml", ".json")


def scan(
    source: str | URL | Engine | Mapping[str, Any] | None = None,
    *,
    env_file: str | os.PathLike[str] | None = None,
    progress: Callable[[str], None] | None = None,
    rules: Rules | None = None,
    sample: bool | SampleOptions = False,
) -> Catalog:
    """Escanea una base y devuelve su catálogo ``scavengr.catalog/v2``.

    Args:
        source: De dónde sale la conexión:

            - una URL de SQLAlchemy, en texto o ``URL``
              (``postgresql://lector:clave@host:5433/scv``); el driver lo elige
              Scavengr;
            - un ``Engine`` propio: se usa tal cual y no se cierra;
            - el dict de configuración (el de ``EnvConfigManager.get_db_config``);
            - nada: la misma configuración que la CLI (variables del proceso,
              ``.env.local``, ``.env`` y ``~/.scavengr.env``).

            Con una URL o la configuración, la sesión se abre en solo lectura en
            PostgreSQL y MySQL/MariaDB, como en ``extract``.
        env_file: Un ``.env`` en lugar de los de la CLI; con él no se pasa
            ``source``.
        progress: Se llama con el paso en curso ("Leyendo columnas…").
        rules: Las reglas de clasificación: un archivo de reglas propio (o varios),
            que se suman a las incluidas, o un ``RuleSet``. Por defecto, las
            incluidas.
        sample: Muestreo opcional de valores (apagado por defecto): ``True`` lee
            hasta 1000 filas por tabla con un tiempo límite de 5 s, y
            ``SampleOptions(rows=..., timeout=...)`` cambia los límites. Necesita
            permiso ``SELECT`` sobre las tablas; guarda solo conteos de patrones en
            ``classification.evidence``, nunca los valores.

    Returns:
        Catalog: El catálogo, con la sensibilidad sugerida de cada columna
        (``Column.classification``). Lo que no se pudo ver va en
        ``catalog.warnings``.

    Raises:
        ConfigError: Si falta configuración, la URL no es válida o trae
            ``odbc_connect``, o se pasan ``source`` y ``env_file`` a la vez.
        UnsupportedSource: Si el motor no es PostgreSQL, MySQL ni SQL Server.
        MissingDependency: Si falta el driver del motor.
        ConnectionFailed: Si no se puede conectar.
        ProcessingError: Si el motor rechaza una consulta de metadatos.

    Warns:
        ScavengrSecurityWarning: Si el usuario puede escribir donde la sesión no se
            puede abrir en solo lectura (SQL Server), o si un ``Engine`` propio no
            la abrió en solo lectura.
    """
    from sqlalchemy import Engine
    from sqlalchemy.engine import URL

    from scavengr.infrastructure import source as source_module
    from scavengr.utils.exceptions import ConfigError

    if source is not None and env_file is not None:
        raise ConfigError(
            "Pasa la base (source) o un .env (env_file), no los dos a la vez."
        )
    owned = not isinstance(source, Engine)
    if isinstance(source, Engine):
        engine = source
    else:
        if isinstance(source, str | URL):
            config = source_module.config_from_url(source)
        elif source is None:
            config = _config_from_env(env_file)
        else:
            config = dict(source)
        engine = source_module.create_engine_from_config(config)
    muestreo = None
    try:
        result = source_module.scan(engine, progress=progress)
        if sample:
            from scavengr.sampling import SampleOptions, sample_catalog

            opciones = sample if isinstance(sample, SampleOptions) else SampleOptions()
            muestreo = sample_catalog(engine, result.catalog, opciones, progress)
    finally:
        if owned:
            engine.dispose()

    for message in result.security_warnings:
        warnings.warn(message, ScavengrSecurityWarning, stacklevel=2)
    if not owned and not result.read_only:
        if engine.dialect.name in _READ_ONLY_ENGINES:
            warnings.warn(
                "La sesión no quedó en solo lectura: el Engine lo armó quien llama y "
                "Scavengr no lo cambia. Scavengr solo ejecuta consultas de lectura; "
                "para que la sesión también lo sea, pásale la URL o la "
                "configuración.",
                ScavengrSecurityWarning,
                stacklevel=2,
            )
    from scavengr.application.classification import classify_catalog

    catalogo = result.catalog
    if muestreo is not None and muestreo.warnings:
        catalogo = catalogo.model_copy(
            update={"warnings": [*catalogo.warnings, *muestreo.warnings]}
        )
    return classify_catalog(
        catalogo, _rules(rules), muestreo.samples if muestreo else None
    )


def _config_from_env(env_file: str | os.PathLike[str] | None) -> dict[str, Any]:
    """La configuración de la CLI, o la de ``env_file``; las variables retiradas se
    avisan como en la CLI."""
    from scavengr.config.env_config import EnvConfigManager

    manager = EnvConfigManager(os.fspath(env_file) if env_file is not None else None)
    for message in manager.retired_warnings():
        warnings.warn(message, UserWarning, stacklevel=3)
    config: dict[str, Any] = manager.get_db_config()
    return config


def load(path: str | os.PathLike[str]) -> Catalog:
    """Lee un catálogo de un archivo: JSON si termina en ``.json``; si no, DBML.

    Un DBML que escribió Scavengr vuelve exacto (lleva el catálogo incrustado); uno
    editado o de otra herramienta se lee con pydbml y lo que no trae se avisa en
    ``catalog.warnings``.

    Raises:
        FileNotFoundError: Si el archivo no existe.
        InputTooLarge: Si pesa más que el límite (DBML 32 MiB, JSON 64 MiB).
        InvalidCatalog: Si el JSON no cumple ``scavengr.catalog/v2``.
        InvalidDBML: Si el DBML no es válido (con línea y columna).
    """
    from scavengr.application.catalog_input import load_catalog

    return load_catalog(os.fspath(path))


def export(
    catalog: Catalog,
    path: str | os.PathLike[str],
    *,
    project_name: str | None = None,
) -> ExportResult:
    """Escribe el catálogo: ``.dbml`` o ``.json``.

    Args:
        catalog: El catálogo.
        path: El archivo; la extensión decide el formato.
        project_name: Nombre del bloque ``Project`` del DBML; por defecto, el de la
            base.

    Returns:
        ExportResult: Qué se escribió. En DBML, ``warnings`` dice lo que va
        comentado porque DBML no lo admite; el JSON lleva el catálogo entero.

    Raises:
        InvalidFormatError: Si la extensión no es ``.dbml`` ni ``.json`` (no se
            escribe nada).
        NotWritable: Si no se puede escribir.
    """
    from scavengr.application.export import export_catalog

    suffix = Path(path).suffix.lower()
    if suffix not in _EXPORT_FORMATS:
        raise InvalidFormatError(suffix, list(_EXPORT_FORMATS))
    try:
        return export_catalog(
            catalog,
            path,
            project_name=project_name or catalog.source.database or "Scavengr",
        )
    except OSError as e:
        raise NotWritable(f"No se puede escribir {os.fspath(path)}: {e}") from e


def dictionary(
    source: Catalog | str | os.PathLike[str],
    path: str | os.PathLike[str],
    *,
    format: str | None = None,
    config: Mapping[str, Any] | None = None,
    rules: Rules | None = None,
) -> DictionaryResult:
    """Escribe el diccionario de datos: una fila por columna con 21 campos.

    Args:
        source: El catálogo, o la ruta de un DBML o de un catálogo JSON.
        path: El archivo de salida: ``.xlsx``, ``.csv`` o ``.json``.
        format: ``excel``, ``csv`` o ``json``, si no sale de la extensión.
        config: Contexto del diccionario (``source_system``, ``country_code``…),
            como el que arma la CLI del ``.env``.
        rules: Las reglas de clasificación, como en :func:`scan`.

    Returns:
        DictionaryResult: Cuántas entradas, el formato, el tamaño, la sensibilidad
        y los avisos (los del catálogo que afectan al diccionario, campos que no se
        pudieron calcular, celdas neutralizadas).

    Raises:
        InvalidFormatError: Si el formato no es excel, csv ni json.
        FileNotFoundError, InputTooLarge, InvalidCatalog, InvalidDBML: Si la entrada
            no se puede leer.
        NotWritable, MissingDependency, ProcessingError: Si no se puede escribir.
    """
    from scavengr.application.dictionary import GenerateDictionary
    from scavengr.utils.validators import validate_output_format

    output_format = validate_output_format(os.fspath(path), format)
    use_case = GenerateDictionary(
        config=dict(config) if config else None, rules=_rules(rules)
    )
    return use_case.run(_input(source), os.fspath(path), output_format)


def report(
    source: Catalog | str | os.PathLike[str],
    path: str | os.PathLike[str],
    *,
    rules: Rules | None = None,
) -> ReportResult:
    """Escribe el informe de calidad del esquema.

    Args:
        source: El catálogo, o la ruta de un DBML o de un catálogo JSON.
        path: El archivo de salida: ``.xlsx`` (5 hojas) o ``.json``.
        rules: Las reglas de clasificación, como en :func:`scan`.

    Returns:
        ReportResult: Tablas y columnas analizadas, la puntuación de calidad y los
        avisos.

    Raises:
        InvalidFormatError: Si la salida no es ``.xlsx`` ni ``.json``.
        FileNotFoundError, InputTooLarge, InvalidCatalog, InvalidDBML: Si la entrada
            no se puede leer.
        MissingDependency, ProcessingError: Si no se puede escribir.
    """
    from scavengr.application.report import GenerateReport

    return GenerateReport(rules=_rules(rules)).run(_input(source), os.fspath(path))


def _rules(rules: Rules | None) -> RuleSet | None:
    """Las reglas de ``rules=``: un RuleSet tal cual; uno o varios archivos, con
    las incluidas antes (:func:`scavengr.rules.load_rules`)."""
    if rules is None:
        return None
    from scavengr.rules import RuleSet, load_rules

    if isinstance(rules, RuleSet):
        return rules
    if isinstance(rules, str | os.PathLike):
        return load_rules([rules])
    return load_rules(list(rules))


def _input(source: Catalog | str | os.PathLike[str]) -> Catalog | str:
    """El catálogo tal cual, o la ruta en texto."""
    if isinstance(source, str | os.PathLike):
        return os.fspath(source)
    return source
