"""Motor de clasificación: aplica un ``RuleSet`` a una columna.

Para cada columna:

1. Normaliza el nombre (``scavengr.rules.tokens``) y anota cada cambio.
2. Busca los términos de las reglas como secuencias de palabras. Si dos coincidencias
   se solapan, manda la más larga (``direccion_ip`` es una IP, no una dirección;
   ``palabra_clave`` no es una credencial).
3. Entre las que quedan, gana el nivel más alto; a igual nivel, la mayor
   ``priority``; a igual prioridad, la categoría cargada primero.
4. Una palabra de contexto no personal en la columna (``genero_producto``) anula la
   coincidencia. Una tabla que no describe personas (``productos``, ``sucursales``)
   anula las categorías que hablan de una persona, salvo que la tabla también diga
   que es de personas (``clientes``).
5. Calcula la confianza (0 a 1) y escribe la explicación.

La confianza no es una probabilidad calibrada: resume qué tan directa fue la
evidencia. Sube con la parte del nombre que explica el término y con una tabla de
personas; baja con cada abreviatura, plural o palabra partida que hubo que
interpretar. Alta desde 0,8; media desde 0,5.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from scavengr.rules import ResolvedCategory, RuleSet
from scavengr.rules.tokens import MAX_CACHE, Normalizador, Palabra, partir

__all__ = ["ALTA", "MEDIA", "Classification", "Classifier", "confidence_label"]

ALTA = 0.8
MEDIA = 0.5
_ORDEN_NIVEL = {"BAJO": 0, "MEDIO": 1, "ALTO": 2, "CRÍTICO": 3}
_MAX_NOMBRE = 512  # caracteres del nombre que ven las expresiones regulares

# Muestreo: validador fuerte -> categoría a la que puede subir la columna; los de
# apoyo solo confirman un nombre que ya los sugiere (sin dígito de verificación,
# muchos números tienen su forma)
_FUERTES = {"luhn": "pago", "nit": "personal", "email": "personal"}
_APOYO = ("cedula", "phone")
_UMBRAL = 0.8
_MIN_NO_NULOS = 5
_DESCRIPCION = {
    "luhn": "pasan Luhn (forma de número de tarjeta)",
    "nit": "son NIT con dígito de verificación válido",
    "email": "tienen forma de correo",
    "cedula": "tienen forma de cédula",
    "phone": "tienen forma de teléfono",
}


def _unir(explicacion: str, frases: list[str]) -> str:
    return " ".join([explicacion, *(f"{f}." for f in frases)])


_SUGERENCIA = (
    "Sugerencia basada en el nombre de la columna y de su tabla; no reemplaza la "
    "revisión del responsable del tratamiento."
)


def confidence_label(confianza: float) -> str:
    """``alta`` desde 0,8, ``media`` desde 0,5 y ``baja`` por debajo."""
    if confianza >= ALTA:
        return "alta"
    if confianza >= MEDIA:
        return "media"
    return "baja"


@dataclass(frozen=True)
class Classification:
    """La sensibilidad sugerida para una columna, con su confianza y su porqué.

    Attributes:
        level: ``CRÍTICO``, ``ALTO``, ``MEDIO`` o ``BAJO``.
        category: Clave de la categoría en las reglas (``personal``, ``ninguna``…).
        label: Etiqueta legal de la categoría.
        regulation: Normativa que aplica.
        retention: Recomendación de retención.
        observations: Observaciones de la categoría.
        sources: Identificadores de las citas (``FUENTES_LEGALES``).
        term: Término que decidió, con ``_`` entre palabras, o vacío.
        package: Paquete de reglas de la categoría.
        confidence: De 0 a 1, con dos decimales.
        explanation: Por qué, en una o varias frases.
        evidence: Los conteos del muestreo que se usaron (``ColumnSample``), o
            ``None`` si no hubo muestreo.
    """

    level: str
    category: str
    label: str
    regulation: str
    retention: str
    observations: str
    sources: tuple[str, ...]
    term: str
    package: str
    confidence: float
    explanation: str
    evidence: Any = None

    @property
    def confidence_label(self) -> str:
        return confidence_label(self.confidence)

    def as_dict(self) -> dict[str, str]:
        """El diccionario de ``SensitivityAnalyzerService.analyze_sensitivity``."""
        return {
            "nivel": self.level,
            "categoria": self.label,
            "normativa": self.regulation,
            "retencion": self.retention,
            "observaciones": self.observations,
            "termino": self.term,
            "fuentes": " ".join(self.sources),
            "confianza": f"{self.confidence:.2f}",
            "confianza_etiqueta": self.confidence_label,
            "explicacion": self.explanation,
        }


@dataclass(frozen=True)
class _Coincidencia:
    inicio: int
    fin: int
    termino: str
    categoria: ResolvedCategory
    # Si es una expresión regular (patterns), y el paquete que la trajo
    expresion: bool = False
    paquete: str = ""

    @property
    def largo(self) -> int:
        return self.fin - self.inicio


class Classifier:
    """Clasifica columnas con un ``RuleSet``."""

    def __init__(self, rules: RuleSet) -> None:
        self._reglas = rules
        self._terminos = [
            (tuple(termino.split()), categoria)
            for categoria in rules.categories.values()
            for termino in categoria.terms
        ]
        # Índice por la primera palabra: cada posición del nombre solo prueba los
        # términos que empiezan con esa palabra.
        self._por_primera: dict[
            str, list[tuple[tuple[str, ...], ResolvedCategory]]
        ] = {}
        for palabras, categoria in self._terminos:
            self._por_primera.setdefault(palabras[0], []).append((palabras, categoria))
        self._tablas: dict[str, tuple[str | None, bool]] = {}
        # A igual nivel y prioridad gana la categoría cargada primero.
        self._orden = {nombre: i for i, nombre in enumerate(rules.categories)}
        vocabulario = {p for palabras, _ in self._terminos for p in palabras}
        self._normalizador = Normalizador(vocabulario, rules.abbreviations)
        self._normalizador_tablas = Normalizador(
            rules.non_personal_tables | rules.person_tables, {}
        )

    def classify(
        self,
        column: str,
        table: str | None = None,
        data_type: str | None = None,
        sample: Any = None,
    ) -> Classification:
        """Sugiere la sensibilidad de una columna.

        Args:
            column: Nombre de la columna.
            table: Nombre de la tabla (con o sin esquema), si se conoce.
            data_type: Tipo de dato; reservado, todavía no cambia el resultado.
            sample: Los conteos del muestreo de la columna (``ColumnSample``: filas,
                no nulos y coincidencias por validador), si se pidió.
        """
        del data_type  # reservado (ver docstring)
        resultado = self._por_nombre(column, table)
        if sample is None:
            return resultado
        return self._con_muestra(resultado, sample, table)

    def _por_nombre(self, column: str, table: str | None) -> Classification:
        partes = partir(column)
        palabras, notas = self._normalizador.normalizar(partes, table)
        textos = [p.texto for p in palabras]
        coincidencias = self._sin_solapes(
            [*self._buscar(textos), *self._expresiones(partes, len(palabras))]
        )
        defecto = self._reglas.categories[self._reglas.default_category]
        notas = [*notas, *self._quitados(textos)]

        if not coincidencias:
            return self._resultado(
                defecto,
                "",
                self._confianza_sin_coincidencia(palabras),
                ["Ningún término de las reglas coincide con el nombre", *notas],
            )

        mejor = max(
            coincidencias,
            key=lambda c: (
                _ORDEN_NIVEL[c.categoria.level],
                c.categoria.priority,
                -self._orden[c.categoria.name],
            ),
        )
        frases = [self._describir(mejor, palabras), *notas]
        otras = [
            c for c in coincidencias if c is not mejor and c.categoria.level != "BAJO"
        ]
        if otras:
            frases.append(
                "también coincide con "
                + ", ".join(f"«{c.termino}» ({c.categoria.label})" for c in otras)
            )

        # Las palabras del propio término no cuentan como contexto
        # (fecha_ingreso_empresa).
        contexto = [
            t
            for i, t in enumerate(textos)
            if t in self._reglas.non_personal_context
            and not mejor.inicio <= i < mejor.fin
        ]
        if contexto and mejor.categoria.level != "BAJO":
            frase = (
                f"Coincide con «{mejor.termino}», pero «{contexto[0]}» indica que la "
                "columna no describe a una persona"
            )
            return self._resultado(defecto, "", 0.8, [frase, *notas], aviso=frase)

        tabla_no_personal, _ = self._tabla(table)
        if tabla_no_personal and mejor.categoria.about_person:
            frase = (
                f"Coincide con «{mejor.termino}», pero la tabla «{table}» no describe "
                f"personas («{tabla_no_personal}»)"
            )
            return self._resultado(defecto, "", 0.75, [frase, *notas], aviso=frase)

        confianza = self._confianza(mejor, palabras, table, len(otras))
        return self._resultado(
            mejor.categoria,
            mejor.termino if mejor.expresion else mejor.termino.replace(" ", "_"),
            confianza,
            frases,
        )

    def _con_muestra(
        self, c: Classification, muestra: Any, tabla: str | None
    ) -> Classification:
        """Aplica la evidencia del muestreo: sube el nivel con un validador fuerte
        (≥ 80 % de los no nulos, y al menos 5), sube la confianza si confirma el
        nombre y la baja si el nombre dice tarjeta y casi nada pasa Luhn. Nunca baja
        el nivel."""
        no_nulos = muestra.non_null
        frases: list[str] = []
        if no_nulos == 0:
            frases.append(f"Muestreo: {muestra.rows} filas, ningún valor no nulo")
            return replace(
                c, explanation=_unir(c.explanation, frases), evidence=muestra
            )
        proporcion = {k: v / no_nulos for k, v in muestra.matches.items()}
        suficiente = no_nulos >= _MIN_NO_NULOS
        tabla_no_personal, _ = self._tabla(tabla)
        for validador, clave in _FUERTES.items():
            if not suficiente or proporcion.get(validador, 0) < _UMBRAL:
                continue
            categoria = self._reglas.categories.get(clave)
            if categoria is None:
                continue
            vio = (
                f"Muestreo: {muestra.matches[validador]} de {no_nulos} valores no "
                f"nulos {_DESCRIPCION[validador]}"
            )
            if categoria.about_person and tabla_no_personal:
                frases.append(f"{vio}, pero la tabla «{tabla}» no describe personas")
                continue
            if _ORDEN_NIVEL[categoria.level] > _ORDEN_NIVEL[c.level]:
                return replace(
                    self._resultado(
                        categoria, "", 0.9, [vio, c.explanation.rstrip(".")]
                    ),
                    evidence=muestra,
                )
            if categoria.name == c.category:
                c = replace(c, confidence=round(min(c.confidence + 0.1, 0.99), 2))
                frases.append(f"{vio}: confirma el nombre")
        for validador in _APOYO:
            if suficiente and c.category == "personal":
                if proporcion.get(validador, 0) >= _UMBRAL:
                    c = replace(c, confidence=round(min(c.confidence + 0.05, 0.99), 2))
                    frases.append(
                        f"Muestreo: {muestra.matches[validador]} de {no_nulos} valores "
                        f"no nulos {_DESCRIPCION[validador]}"
                    )
        if suficiente and c.category == "pago" and proporcion.get("luhn", 0) < 0.2:
            pasan = muestra.matches.get("luhn", 0)
            cuantos = "ninguno" if pasan == 0 else f"solo {pasan}"
            c = replace(c, confidence=round(max(c.confidence - 0.3, 0.05), 2))
            frases.append(
                f"Muestreo: {cuantos} de los {no_nulos} valores no nulos pasa Luhn, "
                "aunque el nombre sugiere una tarjeta"
            )
        if not frases:
            frases.append(
                f"Muestreo: ningún patrón conocido en {no_nulos} valores no nulos de "
                f"{muestra.rows} filas"
            )
        return replace(c, explanation=_unir(c.explanation, frases), evidence=muestra)

    # ----------------------------------------------------------------- pasos

    def _buscar(self, textos: list[str]) -> list[_Coincidencia]:
        return [
            _Coincidencia(
                i,
                i + len(palabras),
                " ".join(palabras),
                categoria,
                paquete=categoria.term_packages.get(" ".join(palabras), ""),
            )
            for i, primera in enumerate(textos)
            for palabras, categoria in self._por_primera.get(primera, ())
            if tuple(textos[i : i + len(palabras)]) == palabras
        ]

    def _quitados(self, textos: list[str]) -> list[str]:
        """Dice qué términos del nombre quitó un paquete (nada en silencio)."""
        if not self._reglas.removed_terms:
            return []
        frase = " ".join(textos)
        return [
            f"«{termino}» no cuenta: el paquete {paquete} lo quitó de «{categoria}»"
            for termino, (categoria, paquete) in self._reglas.removed_terms.items()
            if f" {termino} " in f" {frase} "
        ]

    def _expresiones(self, partes: list[str], largo: int) -> list[_Coincidencia]:
        """Las expresiones regulares de las reglas (RE2, tiempo lineal) sobre el
        nombre partido en palabras y unido con ``_``. Cubren el nombre entero."""
        if not self._reglas.compiled_patterns:
            return []
        nombre = "_".join(partes)[:_MAX_NOMBRE]
        indices = self._reglas.pattern_set.Match(nombre) or []
        categorias = self._reglas.categories
        patrones = self._reglas.compiled_patterns
        return [
            _Coincidencia(
                0,
                max(largo, 1),
                patrones[i][1],
                categorias[patrones[i][0]],
                True,
                patrones[i][2],
            )
            for i in sorted(indices)
        ]

    @staticmethod
    def _sin_solapes(encontradas: list[_Coincidencia]) -> list[_Coincidencia]:
        # Si dos se solapan, manda la más larga; a igual largo, quedan las dos.
        return [
            c
            for c in encontradas
            if not any(
                o.largo > c.largo and o.inicio < c.fin and c.inicio < o.fin
                for o in encontradas
            )
        ]

    def _tabla(self, tabla: str | None) -> tuple[str | None, bool]:
        """(palabra que dice que la tabla no es de personas, es tabla de personas),
        calculado una vez por tabla."""
        if not tabla:
            return None, False
        if tabla not in self._tablas:
            if len(self._tablas) >= MAX_CACHE:
                self._tablas.clear()
            palabras, _ = self._normalizador_tablas.normalizar(
                partir(tabla.split(".")[-1])
            )
            textos = {p.texto for p in palabras}
            de_personas = bool(textos & self._reglas.person_tables)
            no_personales = sorted(textos & self._reglas.non_personal_tables)
            no_personal = None if de_personas or not no_personales else no_personales[0]
            self._tablas[tabla] = (no_personal, de_personas)
        return self._tablas[tabla]

    @staticmethod
    def _describir(c: _Coincidencia, palabras: list[Palabra]) -> str:
        if c.expresion:
            que = f"la expresión «{c.termino}»"
            return (
                f"Coincide con {que}, que el paquete {c.paquete} marca como no sensible"
                if c.categoria.level == "BAJO"
                else f"Coincide con {que} ({c.categoria.label}, paquete {c.paquete})"
            )
        # El paquete que trajo el término, que puede no ser el de la categoría
        paquete = c.paquete or c.categoria.package
        if c.categoria.level == "BAJO":
            frase = (
                f"Coincide con «{c.termino}», que el paquete {paquete} marca como no "
                "sensible"
            )
        else:
            frase = (
                f"Coincide con «{c.termino}» ({c.categoria.label}, paquete {paquete})"
            )
        cambios = []
        for p in palabras[c.inicio : c.fin]:
            if p.cambio == "abreviatura":
                cambios.append(f"«{p.origen}» se leyó como abreviatura de «{p.texto}»")
            elif p.cambio == "singular":
                cambios.append(f"«{p.origen}» se leyó en singular")
            elif p.cambio == "juntas":
                cambios.append(f"«{p.origen}» se separó en palabras")
        unicos = list(dict.fromkeys(cambios))
        return f"{frase}; {'; '.join(unicos)}" if unicos else frase

    def _confianza(
        self,
        c: _Coincidencia,
        palabras: list[Palabra],
        tabla: str | None,
        otras: int,
    ) -> float:
        cobertura = c.largo / len(palabras)
        valor = 0.6 + 0.35 * cobertura
        cambios = {p.cambio for p in palabras[c.inicio : c.fin] if p.cambio}
        valor -= 0.1 * ("abreviatura" in cambios)
        valor -= 0.05 * ("singular" in cambios)
        valor -= 0.1 * ("juntas" in cambios)
        valor -= 0.05 * min(otras, 2)
        if self._tabla(tabla)[1] and c.categoria.about_person:
            valor += 0.05
        return round(max(0.05, min(valor, 0.99)), 2)

    def _confianza_sin_coincidencia(self, palabras: list[Palabra]) -> float:
        # Un nombre que no se entiende (``c1``, ``fe``) puede esconder cualquier cosa.
        descriptivo = any(len(p.texto) >= 3 and p.texto.isalpha() for p in palabras)
        return 0.7 if descriptivo else 0.4

    def _resultado(
        self,
        categoria: ResolvedCategory,
        termino: str,
        confianza: float,
        frases: list[str],
        aviso: str = "",
    ) -> Classification:
        observaciones = f"{categoria.observations} {_SUGERENCIA}"
        if aviso:
            observaciones = f"{aviso}. {observaciones}"
        explicacion = ". ".join(f[0].upper() + f[1:] for f in frases if f) + "."
        return Classification(
            level=categoria.level,
            category=categoria.name,
            label=categoria.label,
            regulation=categoria.regulation,
            retention=categoria.retention,
            observations=observaciones,
            sources=categoria.sources,
            term=termino,
            package=categoria.package,
            confidence=confianza,
            explanation=explicacion,
        )
