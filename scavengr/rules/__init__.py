"""Reglas de clasificación de sensibilidad en YAML (formato ``scavengr.rules/v1``).

Un paquete de reglas define categorías (nivel, etiqueta legal, citas y términos) o
extiende las de otro paquete. Scavengr trae cuatro, que se cargan en este orden:

- ``base``: credenciales, información comercial reservada, la categoría por defecto y
  las palabras que indican que una columna no describe a una persona.
- ``co-ley1581``: datos sensibles, personales, financieros, indirectos y públicos
  según la Ley 1581 de 2012, la Ley 1266 de 2008 y el Decreto 1377 de 2013.
- ``pci``: datos de tarjetas de pago (PCI DSS v4.0.1).
- ``gdpr``: no crea categorías; suma a las de ``co-ley1581`` las citas del RGPD y de
  la LOPDGDD.

Un término es una secuencia de palabras en minúsculas, sin tildes, como las produce el
tokenizador (``numero documento`` coincide con ``NumeroDocumento`` y con
``numero_documento``). Si una columna coincide con dos categorías del mismo nivel,
gana la de mayor ``priority``; a igual prioridad, la que se cargó primero.

El YAML se lee como entrada ajena aunque venga del paquete: tamaño acotado,
``yaml.safe_load`` sin alias, anclas, fusiones ni claves repetidas, y un modelo
estricto que rechaza claves desconocidas y términos que nunca podrían coincidir.
"""

from __future__ import annotations

import datetime
import functools
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib import resources
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)

from scavengr.utils.exceptions import InvalidRules
from scavengr.utils.input_limits import MAX_RULES_BYTES, read_text

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())

__all__ = [
    "BUILTIN_PACKAGES",
    "MAX_RULES_BYTES",
    "RULES_SCHEMA",
    "Category",
    "CategoryExtension",
    "Document",
    "ResolvedCategory",
    "RulePackage",
    "RuleSet",
    "Source",
    "build_rules",
    "builtin_package",
    "default_rules",
    "parse_rules",
    "read_rules_file",
]

RULES_SCHEMA = "scavengr.rules/v1"
BUILTIN_PACKAGES = ("base", "co-ley1581", "pci", "gdpr")

Level = Literal["CRÍTICO", "ALTO", "MEDIO", "BAJO"]

_TERMINO = re.compile(r"[a-z0-9]+(?: [a-z0-9]+)*")
_PALABRA = re.compile(r"[a-z0-9]+")
_MAX_PALABRAS = 8

Id = Annotated[
    str, StringConstraints(strict=True, pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=64)
]
Texto = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=1000)]


def _validar_terminos(terminos: list[str]) -> list[str]:
    vistos: set[str] = set()
    for termino in terminos:
        if not _TERMINO.fullmatch(termino) or len(termino.split()) > _MAX_PALABRAS:
            raise ValueError(
                f"«{termino}» no es un término válido: palabras en minúsculas, sin "
                f"tildes, separadas por un espacio (hasta {_MAX_PALABRAS}), como "
                "«numero documento»"
            )
        if termino in vistos:
            raise ValueError(f"«{termino}» está repetido")
        vistos.add(termino)
    return terminos


def _validar_palabras(palabras: list[str]) -> list[str]:
    for palabra in palabras:
        if not _PALABRA.fullmatch(palabra):
            raise ValueError(
                f"«{palabra}» no es una palabra válida: minúsculas y dígitos, sin "
                "tildes ni espacios"
            )
    if len(set(palabras)) != len(palabras):
        raise ValueError("hay palabras repetidas")
    return palabras


def _validar_abreviaturas(abreviaturas: dict[str, str]) -> dict[str, str]:
    for corta, larga in abreviaturas.items():
        if not _PALABRA.fullmatch(corta):
            raise ValueError(f"«{corta}» no es una abreviatura válida: una palabra")
        _validar_terminos([larga])
        if corta in larga.split():
            raise ValueError(f"«{corta}» no puede expandirse en sí misma")
    return abreviaturas


Terminos = Annotated[list[str], AfterValidator(_validar_terminos)]
Palabras = Annotated[list[str], AfterValidator(_validar_palabras)]
Abreviaturas = Annotated[dict[str, str], AfterValidator(_validar_abreviaturas)]


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Document(_Modelo):
    """Un documento legal consultado, con la huella del archivo descargado."""

    title: Texto
    url: Texto
    consulted: datetime.date
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None

    @field_validator("consulted", mode="before")
    @classmethod
    def _fecha(cls, valor: Any) -> Any:
        # YAML da un date si la fecha va sin comillas; con comillas, un str ISO.
        if isinstance(valor, str):
            return datetime.date.fromisoformat(valor)
        return valor


class Source(_Modelo):
    """Una cita: un documento y la referencia dentro de él."""

    document: Id
    reference: Texto


class Category(_Modelo):
    """Una categoría de sensibilidad con su etiqueta legal y sus términos."""

    level: Level
    priority: Annotated[int, Field(ge=0, le=1000)] = 0
    about_person: bool = True
    label: Texto
    regulation: Texto
    retention: Texto
    observations: Texto
    sources: list[Id] = []
    terms: Terminos = []


class CategoryExtension(_Modelo):
    """Lo que un paquete suma a una categoría de otro."""

    regulation: Texto | None = None
    sources: list[Id] = []
    terms: Terminos = []


class RulePackage(_Modelo):
    """Un archivo de reglas, tal como se lee."""

    schema_: Literal["scavengr.rules/v1"] = Field(alias="schema")
    package: Id
    description: Texto | None = None
    default_category: Id | None = None
    documents: dict[Id, Document] = {}
    sources: dict[Id, Source] = {}
    categories: dict[Id, Category] = {}
    extends: dict[Id, CategoryExtension] = {}
    non_personal_context: Palabras = []
    non_personal_tables: Palabras = []
    person_tables: Palabras = []
    abbreviations: Abreviaturas = {}


@dataclass(frozen=True)
class ResolvedCategory:
    """Una categoría con las extensiones de todos los paquetes aplicadas."""

    name: str
    level: str
    priority: int
    label: str
    regulation: str
    retention: str
    observations: str
    sources: tuple[str, ...]
    terms: tuple[str, ...]
    package: str
    about_person: bool = True


@dataclass(frozen=True)
class RuleSet:
    """Las reglas con las que clasifica ``SensitivityAnalyzerService``.

    ``categories`` conserva el orden de carga, que desempata a igual prioridad.
    """

    packages: tuple[str, ...]
    categories: dict[str, ResolvedCategory]
    default_category: str
    non_personal_context: frozenset[str]
    documents: dict[str, Document]
    sources: dict[str, Source]
    non_personal_tables: frozenset[str] = frozenset()
    person_tables: frozenset[str] = frozenset()
    abbreviations: dict[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------- lectura


class _Cargador(yaml.SafeLoader):
    """``SafeLoader`` sin alias, anclas, fusiones ni claves repetidas."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        # types-PyYAML no anota peek_event
        evento = self.peek_event()  # type: ignore[no-untyped-call]
        if isinstance(evento, yaml.AliasEvent) or getattr(evento, "anchor", None):
            raise yaml.MarkedYAMLError(
                problem="no se admiten alias ni anclas (& y *)",
                problem_mark=evento.start_mark,
            )
        return super().compose_node(parent, index)

    def construct_mapping(self, node: Any, deep: bool = False) -> Any:
        vistas: set[Any] = set()
        for clave, _ in node.value:
            if not isinstance(clave, yaml.ScalarNode):
                raise yaml.MarkedYAMLError(
                    problem="las claves deben ser texto",
                    problem_mark=clave.start_mark,
                )
            if clave.tag == "tag:yaml.org,2002:merge":
                raise yaml.MarkedYAMLError(
                    problem="no se admiten fusiones (<<)",
                    problem_mark=clave.start_mark,
                )
            valor = self.construct_object(clave, deep=True)
            if valor in vistas:
                raise yaml.MarkedYAMLError(
                    problem=f"la clave «{valor}» está repetida",
                    problem_mark=clave.start_mark,
                )
            vistas.add(valor)
        return super().construct_mapping(node, deep=deep)


def _donde(marca: Any) -> str:
    return f"línea {marca.line + 1}, columna {marca.column + 1}" if marca else ""


def parse_rules(text: str, source: str = "<reglas>") -> RulePackage:
    """Lee un paquete de reglas desde el texto de un YAML.

    Raises:
        InvalidRules: Si no es YAML seguro o no cumple ``scavengr.rules/v1``; el
            mensaje dice ``source`` y, si aplica, la línea y la columna.
    """
    try:
        # _Cargador hereda de SafeLoader: solo construye tipos básicos de YAML.
        datos = yaml.load(text, Loader=_Cargador)  # nosec B506
    except yaml.MarkedYAMLError as e:
        marca = e.problem_mark or e.context_mark
        raise InvalidRules(
            f"{source}: no es un YAML válido ({_donde(marca)}): {e.problem}"
        ) from e
    except yaml.YAMLError as e:
        raise InvalidRules(f"{source}: no es un YAML válido: {e}") from e
    if not isinstance(datos, dict):
        raise InvalidRules(
            f"{source}: debe ser un mapa con schema: {RULES_SCHEMA} en la raíz"
        )
    if datos.get("schema") != RULES_SCHEMA:
        raise InvalidRules(
            f"{source}: schema es {datos.get('schema')!r}; Scavengr lee {RULES_SCHEMA}"
        )
    try:
        return RulePackage.model_validate(datos)
    except ValidationError as e:
        problemas = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'raíz'}: {err['msg']}"
            for err in e.errors()
        )
        raise InvalidRules(f"{source}: no cumple {RULES_SCHEMA}: {problemas}") from e


def read_rules_file(path: str, *, max_bytes: int = MAX_RULES_BYTES) -> RulePackage:
    """Lee un paquete de reglas desde un archivo YAML en UTF-8.

    Raises:
        InputTooLarge: Si pesa más que ``max_bytes`` (1 MiB por defecto).
        InvalidRules: Si no es YAML seguro o no cumple ``scavengr.rules/v1``.
    """
    try:
        texto = read_text(
            path, max_bytes=max_bytes, label="el archivo de reglas", encoding="utf-8"
        )
    except UnicodeDecodeError as e:
        raise InvalidRules(f"{path}: no está en UTF-8") from e
    return parse_rules(texto, source=path)


def builtin_package(name: str) -> RulePackage:
    """Uno de los paquetes que trae Scavengr (``BUILTIN_PACKAGES``)."""
    if name not in BUILTIN_PACKAGES:
        raise InvalidRules(
            f"No hay un paquete de reglas «{name}»; los incluidos son "
            f"{', '.join(BUILTIN_PACKAGES)}"
        )
    archivo = resources.files(__name__) / "packages" / f"{name}.yaml"
    datos = archivo.read_bytes()
    if len(datos) > MAX_RULES_BYTES:
        raise InvalidRules(f"{name}.yaml pesa más que {MAX_RULES_BYTES} bytes")
    return parse_rules(datos.decode("utf-8"), source=f"{name}.yaml")


# ------------------------------------------------------------------ combinación


def build_rules(packages: Sequence[RulePackage]) -> RuleSet:
    """Combina paquetes en el orden dado.

    Raises:
        InvalidRules: Si dos paquetes definen la misma categoría, documento o fuente;
            si una extensión apunta a una categoría que no existe; si un término
            queda en dos categorías; si una cita no existe; o si no hay exactamente
            una categoría por defecto.
    """
    categorias: dict[str, dict[str, Any]] = {}
    documentos: dict[str, Document] = {}
    fuentes: dict[str, Source] = {}
    contexto: list[str] = []
    tablas_no_personales: list[str] = []
    tablas_de_personas: list[str] = []
    abreviaturas: dict[str, str] = {}
    por_defecto: tuple[str, str] | None = None

    for paquete in packages:
        nombre = paquete.package
        repetidos = (set(paquete.documents) & set(documentos)) | (
            set(paquete.sources) & set(fuentes)
        )
        if repetidos:
            raise InvalidRules(
                f"{nombre}: ya existen los documentos o fuentes {sorted(repetidos)}"
            )
        documentos.update(paquete.documents)
        fuentes.update(paquete.sources)
        for clave, categoria in paquete.categories.items():
            if clave in categorias:
                raise InvalidRules(
                    f"{nombre}: la categoría «{clave}» ya la define "
                    f"{categorias[clave]['package']}; para sumarle algo usa extends"
                )
            categorias[clave] = {
                **categoria.model_dump(),
                "regulation": [categoria.regulation],
                "package": nombre,
            }
        for clave, extension in paquete.extends.items():
            if clave not in categorias:
                raise InvalidRules(
                    f"{nombre}: extends «{clave}», pero ninguna regla anterior define "
                    "esa categoría"
                )
            destino = categorias[clave]
            if extension.regulation:
                destino["regulation"].append(extension.regulation)
            destino["sources"] = [*destino["sources"], *extension.sources]
            destino["terms"] = [*destino["terms"], *extension.terms]
        if paquete.default_category:
            if por_defecto:
                raise InvalidRules(
                    f"{nombre}: default_category ya la fija {por_defecto[0]}"
                )
            por_defecto = (nombre, paquete.default_category)
        contexto.extend(paquete.non_personal_context)
        tablas_no_personales.extend(paquete.non_personal_tables)
        tablas_de_personas.extend(paquete.person_tables)
        for corta, larga in paquete.abbreviations.items():
            if corta in abreviaturas:
                raise InvalidRules(f"{nombre}: la abreviatura «{corta}» ya existe")
            abreviaturas[corta] = larga

    if por_defecto is None:
        raise InvalidRules("Ningún paquete fija default_category")
    if por_defecto[1] not in categorias:
        raise InvalidRules(
            f"{por_defecto[0]}: default_category «{por_defecto[1]}» no es una categoría"
        )

    ambas = set(tablas_no_personales) & set(tablas_de_personas)
    if ambas:
        raise InvalidRules(
            f"{sorted(ambas)} está en non_personal_tables y en person_tables"
        )
    duenos: dict[str, str] = {}
    for clave, datos in categorias.items():
        for termino in datos["terms"]:
            muertas = set(termino.split()) & set(abreviaturas)
            if muertas:
                raise InvalidRules(
                    f"El término «{termino}» de «{clave}» usa la abreviatura "
                    f"«{sorted(muertas)[0]}», que siempre se expande: nunca "
                    "coincidiría; escríbelo con la palabra completa"
                )
            if termino in duenos:
                raise InvalidRules(
                    f"El término «{termino}» está en «{duenos[termino]}» y en "
                    f"«{clave}»: cada término va en una sola categoría"
                )
            duenos[termino] = clave
        for fuente in datos["sources"]:
            if fuente not in fuentes:
                raise InvalidRules(
                    f"La categoría «{clave}» cita «{fuente}», que no existe"
                )
    for clave, fuente in fuentes.items():
        if fuente.document not in documentos:
            raise InvalidRules(
                f"La fuente «{clave}» cita el documento «{fuente.document}», "
                "que no existe"
            )

    return RuleSet(
        packages=tuple(p.package for p in packages),
        categories={
            clave: ResolvedCategory(
                name=clave,
                level=d["level"],
                priority=d["priority"],
                label=d["label"],
                regulation="; ".join(d["regulation"]),
                retention=d["retention"],
                observations=d["observations"],
                sources=tuple(d["sources"]),
                terms=tuple(d["terms"]),
                package=d["package"],
                about_person=d["about_person"],
            )
            for clave, d in categorias.items()
        },
        default_category=por_defecto[1],
        non_personal_context=frozenset(contexto),
        documents=documentos,
        sources=fuentes,
        non_personal_tables=frozenset(tablas_no_personales),
        person_tables=frozenset(tablas_de_personas),
        abbreviations=abreviaturas,
    )


@functools.cache
def default_rules() -> RuleSet:
    """Las reglas de los cuatro paquetes incluidos, en su orden."""
    return build_rules([builtin_package(n) for n in BUILTIN_PACKAGES])
