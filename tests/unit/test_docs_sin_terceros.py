"""La portada de la documentación no carga código de terceros (PR 10f, privacidad).

El diagrama de arquitectura de ``docs/index.md`` era Mermaid, y Material lo carga desde
``unpkg.com``: cada visita a la portada le pasaba la IP del visitante a un tercero, lo
mismo por lo que en el PR 10d se dejó de cargar Google Fonts. Ahora es texto.

Mermaid sigue configurado en ``mkdocs.yml`` como respaldo (decisión del autor): Material
solo lo descarga en una página que tenga un bloque ``mermaid``, así que configurarlo no
hace peticiones. Usarlo en una página sí: ver DEPLOYMENT.md.
"""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def test_la_portada_no_renderiza_mermaid():
    portada = (RAIZ / "docs" / "index.md").read_text(encoding="utf-8")
    # Fuera de los comentarios HTML: un bloque comentado no se renderiza ni carga nada
    visible = re.sub(r"<!--.*?-->", "", portada, flags=re.S)
    assert "```mermaid" not in visible


def test_la_portada_tiene_el_diagrama_en_texto():
    portada = (RAIZ / "docs" / "index.md").read_text(encoding="utf-8")
    assert "## Arquitectura" in portada
    assert "cli.py" in portada and "infrastructure" in portada
