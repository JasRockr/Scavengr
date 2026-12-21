"""La documentación pública no anuncia como limitación lo que ya se corrigió.

Un hallazgo de la auditoría (C1, A2, M3, N12…) está corregido cuando el CHANGELOG de la
versión en curso lo cita entre paréntesis, así: `(C2)`. Un arreglo parcial se escribe
`(C5 parcial)` y no cuenta como cerrado.

- Ningún hallazgo corregido aparece en el README, en `index.html` ni en `docs/guide/`.
- La sección "Estado del proyecto" del README y la tarjeta de limitaciones de
  `index.html`
  (atributo `data-hallazgos`) listan los mismos hallazgos abiertos.
"""

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
ID = re.compile(r"\b([CAMN]\d{1,2})\b")
CERRADO = re.compile(r"\(([CAMN]\d{1,2})\)")


def _leer(ruta):
    return (RAIZ / ruta).read_text(encoding="utf-8")


def _cerrados():
    # Todas las versiones, no solo [Unreleased]: al publicar, los hallazgos cerrados
    # pasan a la sección de su versión y siguen cerrados
    changelog = _leer("CHANGELOG.md")
    inicio = changelog.index("## [Unreleased]")
    cerrados = set(CERRADO.findall(changelog[inicio:]))
    assert {"C1", "C2", "A4"} <= cerrados, (
        "el CHANGELOG ya no lista los hallazgos cerrados"
    )
    return cerrados


def _estado_readme():
    readme = _leer("README.md")
    inicio = readme.index("## Estado del proyecto")
    fin = readme.index("\n## ", inicio + 1)
    return set(ID.findall(readme[inicio:fin]))


def _tarjeta_index():
    match = re.search(r'data-hallazgos="([^"]*)"', _leer("index.html"))
    assert match, (
        "index.html: falta data-hallazgos en la tarjeta de limitaciones conocidas"
    )
    return set(match.group(1).split())


PUBLICOS = [
    "README.md",
    "index.html",
    *sorted(p.relative_to(RAIZ).as_posix() for p in (RAIZ / "docs/guide").glob("*.md")),
]


@pytest.mark.parametrize("ruta", PUBLICOS)
def test_no_anuncia_hallazgos_corregidos(ruta):
    texto = _leer(ruta)
    vistos = {}
    for match in ID.finditer(texto):
        vistos.setdefault(match.group(1), texto[: match.start()].count("\n") + 1)
    corregidos = {
        hallazgo: linea for hallazgo, linea in vistos.items() if hallazgo in _cerrados()
    }
    assert not corregidos, (
        f"{ruta} menciona hallazgos que el CHANGELOG da por corregidos (hallazgo: "
        f"línea): {corregidos}"
    )


def test_readme_e_index_listan_los_mismos_abiertos():
    readme, index = _estado_readme(), _tarjeta_index()
    assert readme == index, (
        f"Solo en el README: {sorted(readme - index)}; solo en index.html: "
        f"{sorted(index - readme)}"
    )


def test_los_abiertos_no_estan_cerrados():
    assert not (_tarjeta_index() & _cerrados())


def test_readme_sin_enlaces_relativos():
    """El README es la página del paquete en PyPI, donde un enlace relativo no lleva a
    ningún lado: los enlaces y las imágenes van con su URL completa."""
    import re
    from pathlib import Path

    texto = (Path(__file__).resolve().parents[2] / "README.md").read_text(
        encoding="utf-8"
    )
    relativos = [
        destino
        for destino in re.findall(r"\]\(([^)\s]+)\)", texto)
        if not re.match(r"(https?://|mailto:|#)", destino)
    ]
    assert relativos == []


# La auditoría pone las reglas configurables y el muestreo en la Fase 2 (Clasificación,
# v0.6); la Fase 1 es el núcleo de librería. Decisión D1 del plan de la Fase 1.
FASE_EQUIVOCADA = re.compile(
    r"(reglas configurables|muestreo)[^.]*?\bFase 1\b", re.IGNORECASE | re.DOTALL
)

DOCUMENTACION_PUBLICA = [
    "README.md",
    "index.html",
    *sorted(
        p.relative_to(RAIZ).as_posix()
        for p in (RAIZ / "docs").rglob("*.md")
        if "_privado" not in p.parts and "auditoria-tecnica" not in p.parts
    ),
]


@pytest.mark.parametrize("ruta", DOCUMENTACION_PUBLICA)
def test_reglas_y_muestreo_en_la_fase_2(ruta):
    match = FASE_EQUIVOCADA.search(_leer(ruta))
    assert not match, (
        f"{ruta}: {match.group(0)!r} (son de la Fase 2, según la auditoría)"
    )
