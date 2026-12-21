"""La página de inicio (index.html): sin terceros, accesible y con capturas reales.

La página se publica en la raíz del sitio. No carga fuentes, scripts ni imágenes de
otros
dominios: para una herramienta de protección de datos, cargar fuentes de un tercero le
pasaría la IP de cada visitante. Las capturas las genera scripts/capturas_pagina.py
contra el laboratorio (tests/integration/lab/test_capturas_pagina.py comprueba que están
al día).
"""

import re
from html.parser import HTMLParser
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
INDICE = RAIZ / "index.html"
EXTERNO = re.compile(r"^(https?:)?//", re.I)


class _Etiquetas(HTMLParser):
    def __init__(self):
        super().__init__()
        self.etiquetas = []
        self.estilos = []
        self._en_estilo = False

    def handle_starttag(self, tag, attrs):
        self.etiquetas.append((tag, dict(attrs)))
        self._en_estilo = tag == "style"

    def handle_endtag(self, tag):
        if tag == "style":
            self._en_estilo = False

    def handle_data(self, data):
        if self._en_estilo:
            self.estilos.append(data)


def _pagina():
    parser = _Etiquetas()
    parser.feed(INDICE.read_text(encoding="utf-8"))
    return parser


def test_sin_recursos_de_terceros():
    pagina = _pagina()
    for tag, attrs in pagina.etiquetas:
        if tag in ("script", "img", "iframe", "source"):
            assert not EXTERNO.match(attrs.get("src") or ""), (tag, attrs)
        if tag == "link":
            assert not EXTERNO.match(attrs.get("href") or ""), attrs
    css = "".join(pagina.estilos)
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css) and "@import" not in css


def test_imagenes_locales_y_con_texto_alternativo():
    imagenes = [attrs for tag, attrs in _pagina().etiquetas if tag == "img"]
    assert len(imagenes) == 2
    for attrs in imagenes:
        assert (RAIZ / attrs["src"]).is_file(), attrs["src"]
        assert attrs["alt"].startswith("Salida real de la terminal: $ scavengr ")
        assert attrs.get("width") and attrs.get("height")


def test_capturas_generadas_y_sin_fuentes_de_terceros():
    texto = INDICE.read_text(encoding="utf-8")
    for nombre in ("extract", "seguridad", "diccionario"):
        bloque = re.search(
            rf"<!-- captura:{nombre} -->(.*?)<!-- /captura:{nombre} -->", texto, re.S
        )
        assert bloque and bloque.group(1).strip(), nombre
    for svg in (RAIZ / "assets" / "capturas").glob("*.svg"):
        contenido = svg.read_text(encoding="utf-8")
        assert "@font-face" not in contenido
        assert not re.search(r"url\(\s*['\"]?(https?:)?//", contenido), svg.name


def test_tema_sin_javascript_y_accesible():
    pagina = _pagina()
    (boton,) = [attrs for tag, attrs in pagina.etiquetas if attrs.get("id") == "tema"]
    assert "hidden" in boton and boton.get("aria-label")
    (html,) = [attrs for tag, attrs in pagina.etiquetas if tag == "html"]
    assert html["lang"] == "es" and html["data-theme"] == "oscuro"


def test_el_sitio_publica_las_capturas():
    workflow = (RAIZ / ".github" / "workflows" / "docs.yml").read_text(encoding="utf-8")
    assert "cp -r assets _site/" in workflow


def _comandos_del_readme():
    readme = (RAIZ / "README.md").read_text(encoding="utf-8")
    return re.findall(r"^(curl -fsSL \S+ \| sh|irm \S+ \| iex)$", readme, re.M)


def _seccion(clase):
    html = INDICE.read_text(encoding="utf-8")
    encontrada = re.search(
        rf'<section class="contenedor {clase}"[^>]*>(.*?)</section>', html, re.S
    )
    assert encontrada, f"falta la sección {clase}"
    return encontrada.group(1)


def test_la_pagina_instala_con_el_instalador():
    """Con la 0.0.5 en PyPI, la página muestra el instalador propio, la vía principal de
    instalación, con los mismos comandos que el README; pip queda en la guía. Va en un
    bloque propio bajo la portada, no en la columna del título."""
    instalar = _seccion("instalar")
    comandos = _comandos_del_readme()
    assert len(comandos) == 2, comandos
    for comando in comandos:
        assert comando in instalar, comando
    assert "pip install" not in instalar
    assert 'href="docs/guide/installation/"' in instalar
    assert "curl -fsSL" not in _seccion("portada")


class _Botones(HTMLParser):
    def __init__(self):
        super().__init__()
        self.botones = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "button" and "data-copiar" in attrs:
            self.botones.append(attrs)


def test_botones_de_copiar_sin_javascript_y_accesibles():
    """Cada comando tiene un botón que copia exactamente ese comando. Sin JavaScript no
    aparecen (no harían nada), tienen nombre accesible y el resultado se anuncia."""
    parser = _Botones()
    parser.feed(_seccion("instalar"))
    copian = sorted(boton["data-copiar"] for boton in parser.botones)
    assert copian == sorted(_comandos_del_readme())
    for boton in parser.botones:
        assert boton.get("type") == "button"
        assert "hidden" in boton
        assert boton.get("aria-label", "").startswith("Copiar")
    assert 'role="status"' in _seccion("instalar")


def test_copiar_no_falla_en_silencio():
    """Si el portapapeles no está disponible, el script intenta otra vía y, si tampoco
    puede, lo dice y deja el comando seleccionado."""
    html = INDICE.read_text(encoding="utf-8")
    assert "navigator.clipboard" in html and 'execCommand("copy")' in html
    assert "No se pudo copiar" in html


def test_captura_del_instalador_contra_pypi():
    """La captura del instalador muestra lo que obtiene quien lo ejecuta: la versión de
    PyPI, no el código del repositorio."""
    script = (RAIZ / "scripts" / "capturas_pagina.py").read_text(encoding="utf-8")
    orden = re.search(
        r'^ORDEN_INSTALADOR = (\(.*?\)|"[^"\n]*")', script, re.S | re.M
    ).group(1)
    assert "--from" not in orden and "git+" not in orden


def test_bienvenida_con_la_version_del_ultimo_corte_del_changelog():
    """La bienvenida capturada muestra la versión que obtiene quien instala: la del
    último
    corte del CHANGELOG. Con la versión de setuptools-scm, después de publicar la 0.0.5
    decía 0.0.6, que todavía no existe."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "capturas_pagina", RAIZ / "scripts" / "capturas_pagina.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    changelog = (RAIZ / "CHANGELOG.md").read_text(encoding="utf-8")
    ultima = re.search(r"^## \[(\d+(?:\.\d+)+)\]", changelog, re.M).group(1)
    assert modulo._version_publicada() == ultima


def _script_de_capturas():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "capturas_pagina", RAIZ / "scripts" / "capturas_pagina.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class _Proceso:
    def __init__(self, codigo, salida):
        self.returncode, self.stdout, self.stderr = codigo, salida.encode(), b""


def test_captura_del_instalador_reintenta_si_pypi_no_responde(monkeypatch):
    """Ahora la captura consulta PyPI: un fallo de red pasajero se reintenta una vez en
    lugar de romper la prueba del CI. Cualquier otro error del instalador sigue
    fallando."""
    import subprocess

    respuestas = [
        _Proceso(1, "Error: No pude consultar la versión publicada en PyPI (x)."),
        _Proceso(0, "Versión: 0.0.5 (PyPI)\n"),
    ]
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: respuestas.pop(0))
    assert _script_de_capturas()._instalador() == "Versión: 0.0.5 (PyPI)\n"


def test_captura_del_instalador_no_reintenta_otros_errores(monkeypatch):
    import subprocess

    import pytest

    llamadas = []

    def run(*a, **k):
        llamadas.append(1)
        return _Proceso(1, "Error: otra cosa")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(SystemExit):
        _script_de_capturas()._instalador()
    assert len(llamadas) == 1
