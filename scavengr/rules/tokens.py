"""Tokenizador de nombres de columnas y tablas para la clasificación.

``partir`` separa un nombre en palabras en minúsculas y sin tildes (snake_case,
camelCase, PascalCase, MAYÚSCULAS y dígitos). ``Normalizador`` lleva cada palabra a
la forma del vocabulario de las reglas y anota cada cambio, para que la explicación
de la clasificación diga qué se hizo:

- quita los conectores (``fecha_de_nacimiento``, ``date_of_birth``);
- descarta el prefijo de la tabla (``cli_`` en ``clientes``);
- expande las abreviaturas de las reglas (``nro`` → ``numero``);
- pasa a singular las palabras que el vocabulario solo conoce en singular;
- separa palabras juntas (``fechanacimiento``) solo si todas las partes son palabras
  del vocabulario.

Todo es lineal en la longitud del nombre salvo la separación de palabras juntas, que
es cuadrática y se aplica a palabras de hasta ``MAX_JUNTAS`` letras.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

__all__ = ["CONECTORES", "MAX_CACHE", "MAX_JUNTAS", "Normalizador", "Palabra", "partir"]

# Conectores que no aportan al significado de un nombre de columna.
CONECTORES = frozenset(
    {"de", "del", "la", "las", "el", "los", "y", "e", "o", "u", "en", "para", "por"}
    | {"of", "the", "and", "or", "for", "in"}
)
MAX_JUNTAS = 40
MAX_CACHE = 50_000
"""Palabras en caché por normalizador; al llenarse se vacía (memoria acotada)."""
_MIN_PARTE = 3
_MIN_JUNTA = 6
_MAX_PREFIJO = 4
_MIN_CONOCIDA = 6
_MIN_DESCONOCIDA = 4

_PARTES = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def partir(nombre: str) -> list[str]:
    """``NumeroDocumento`` -> [numero, documento]; ``dirección_IP`` -> [direccion,
    ip]."""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", nombre) if not unicodedata.combining(c)
    )
    palabras: list[str] = []
    for parte in re.split(r"[^A-Za-z0-9]+", sin_tildes):
        palabras.extend(p.lower() for p in _PARTES.findall(parte))
    return palabras


@dataclass(frozen=True)
class Palabra:
    """Una palabra normalizada y de dónde salió (``origen``) si cambió."""

    texto: str
    origen: str
    cambio: str = ""  # "abreviatura", "singular", "juntas" o ""


class Normalizador:
    """Lleva las palabras de un nombre a la forma del vocabulario.

    Args:
        vocabulario: Las palabras que aparecen en los términos de las reglas.
        abreviaturas: Abreviatura -> expansión (una o varias palabras).
    """

    def __init__(self, vocabulario: Iterable[str], abreviaturas: dict[str, str]):
        self._abreviaturas = abreviaturas
        # Caché por palabra: los nombres de columna se repiten mucho entre tablas.
        self._cache: dict[str, list[Palabra]] = {}
        self._conocidas = frozenset(vocabulario) | {
            p for larga in abreviaturas.values() for p in larga.split()
        }

    def conocida(self, palabra: str) -> bool:
        return palabra in self._conocidas

    def singular(self, palabra: str) -> str | None:
        """La forma singular conocida de ``palabra``, si la hay y es distinta."""
        if palabra in self._conocidas:
            return None
        if palabra.endswith("ies") and palabra[:-3] + "y" in self._conocidas:
            return palabra[:-3] + "y"  # surgeries -> surgery
        for corte in ("es", "s"):
            if palabra.endswith(corte) and palabra[: -len(corte)] in self._conocidas:
                return palabra[: -len(corte)]
        return None

    def _forma(self, parte: str) -> list[str] | None:
        """Las palabras conocidas que representa ``parte``: ella misma, su singular
        o la expansión de una abreviatura (``num`` -> numero)."""
        if parte in self._conocidas:
            return [parte]
        if parte in self._abreviaturas:
            return self._abreviaturas[parte].split()
        singular = self.singular(parte)
        return [singular] if singular else None

    def _juntas(self, palabra: str) -> list[str] | None:
        """``fechanacimiento`` -> [fecha, nacimiento]; ``None`` si no se puede.

        Primero intenta partir toda la palabra en palabras conocidas (de al menos tres
        letras), con la menor cantidad de partes. Si no puede, acepta dos partes donde
        una es conocida y tiene al menos seis letras (``ingresosmensuales`` ->
        [ingreso, mensuales]) y la otra, al menos cuatro: con menos, ``tokenizer``
        daría «token» y ``pronombre``, «nombre».
        """
        n = len(palabra)
        if n < _MIN_JUNTA or n > MAX_JUNTAS or palabra in self._conocidas:
            return None
        mejor: list[list[str] | None] = [None] * (n + 1)
        mejor[0] = []
        for fin in range(_MIN_PARTE, n + 1):
            for inicio in range(0, fin - _MIN_PARTE + 1):
                previo = mejor[inicio]
                if previo is None:
                    continue
                forma = self._forma(palabra[inicio:fin])
                if forma is None:
                    continue
                candidato = [*previo, *forma]
                actual = mejor[fin]
                if actual is None or len(candidato) < len(actual):
                    mejor[fin] = candidato
        resultado = mejor[n]
        if resultado and len(resultado) > 1:
            return resultado
        return self._dos_partes(palabra)

    def _dos_partes(self, palabra: str) -> list[str] | None:
        opciones: list[tuple[int, list[str]]] = []
        for corte in range(_MIN_PARTE, len(palabra) - _MIN_PARTE + 1):
            izquierda, derecha = palabra[:corte], palabra[corte:]
            for conocida, otra, primero in (
                (izquierda, derecha, True),
                (derecha, izquierda, False),
            ):
                forma = self._forma(conocida)
                if (
                    forma is None
                    or len(conocida) < _MIN_CONOCIDA
                    or len(otra) < _MIN_DESCONOCIDA
                ):
                    continue
                partes = [*forma, otra] if primero else [otra, *forma]
                opciones.append((len(conocida), partes))
        if not opciones:
            return None
        return max(opciones, key=lambda o: o[0])[1]

    def normalizar(
        self, palabras: list[str], tabla: str | None = None
    ) -> tuple[list[Palabra], list[str]]:
        """Devuelve las palabras normalizadas y las notas de lo que se descartó."""
        notas: list[str] = []
        utiles = [p for p in palabras if p not in CONECTORES]
        if len(utiles) < len(palabras):
            quitados = [p for p in palabras if p in CONECTORES]
            notas.append(f"se ignoraron los conectores «{' '.join(quitados)}»")
        if tabla and len(utiles) > 1 and self._es_prefijo_de_tabla(utiles[0], tabla):
            notas.append(f"«{utiles[0]}» es el prefijo de la tabla «{tabla}»")
            utiles = utiles[1:]

        salida: list[Palabra] = []
        for palabra in utiles:
            if palabra not in self._cache:
                if len(self._cache) >= MAX_CACHE:
                    self._cache.clear()
                self._cache[palabra] = self._palabra(palabra)
            salida.extend(self._cache[palabra])
        return salida, notas

    def _palabra(self, palabra: str) -> list[Palabra]:
        if palabra in self._abreviaturas:
            return [
                Palabra(larga, palabra, "abreviatura")
                for larga in self._abreviaturas[palabra].split()
            ]
        singular = self.singular(palabra)
        if singular:
            return [Palabra(singular, palabra, "singular")]
        partes = self._juntas(palabra)
        if partes:
            return [Palabra(p, palabra, "juntas") for p in partes]
        return [Palabra(palabra, palabra)]

    def _es_prefijo_de_tabla(self, palabra: str, tabla: str) -> bool:
        """``cli`` en ``clientes``, ``usr`` en ``usuarios``: hasta cuatro letras que
        no son una palabra del vocabulario ni una abreviatura, empiezan como la
        tabla y aparecen en orden en su nombre."""
        if not (2 <= len(palabra) <= _MAX_PREFIJO) or not palabra.isalpha():
            return False
        if palabra in self._conocidas or palabra in self._abreviaturas:
            return False
        nombre = "".join(partir(tabla.split(".")[-1]))
        if not nombre.startswith(palabra[0]):
            return False
        letras = iter(nombre)
        return all(letra in letras for letra in palabra)
