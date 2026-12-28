"""Publicación en PyPI con Trusted Publishing (PR 11a, decisión del autor del 14 dic
2026).

Antes se publicaba con ``scripts/publish.ps1`` desde el equipo del autor: con un token
de PyPI en ``~/.pypirc`` y una detección de la rama protegida (``git push --dry-run``)
que no veía las reglas del servidor, así que con el rol de administrador habría
empujado el release a ``main`` sin pasar el CI. Ahora publica GitHub Actions al publicar
una Release: sin tokens (OIDC), con el tag verificado contra la versión que se
construye,
un solo build y la aprobación del autor en el entorno ``pypi``.
"""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
FLUJO = RAIZ / ".github" / "workflows" / "publish.yml"


def _flujo() -> str:
    return FLUJO.read_text(encoding="utf-8")


def _job(nombre: str) -> str:
    texto = _flujo()
    inicio = texto.index(f"\n  {nombre}:\n")
    siguiente = re.search(r"\n  [a-z][\w-]*:\n", texto[inicio + 1 :])
    return (
        texto[inicio : inicio + 1 + siguiente.start()] if siguiente else texto[inicio:]
    )


def test_se_dispara_solo_al_publicar_una_release():
    texto = _flujo()
    assert re.search(r"on:\n  release:\n    types: \[published\]\n", texto)
    assert "push:" not in texto and "workflow_dispatch" not in texto


def test_permisos_minimos_y_oidc_solo_al_publicar():
    texto = _flujo()
    assert re.search(r"\npermissions:\n  contents: read\n", texto)
    assert texto.count("id-token: write") == 1
    publicar = _job("publish")
    assert "id-token: write" in publicar
    assert re.search(r"environment:\n\s+name: pypi\n", publicar)
    assert "id-token" not in _job("build")


def test_sin_tokens_ni_secretos():
    texto = _flujo()
    assert "secrets." not in texto
    assert "password" not in texto.lower() and "PYPI_TOKEN" not in texto


def test_acciones_fijadas_por_sha():
    usos = re.findall(r"uses: ([^\s#]+)", _flujo())
    assert usos
    for uso in usos:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uso), uso
    assert any(u.startswith("pypa/gh-action-pypi-publish@") for u in usos)


def test_el_tag_tiene_que_ser_la_version_que_se_construye():
    build = _job("build")
    assert "github.event.release.tag_name" in build
    assert "twine check --strict" in build
    # Un solo build: publish sube lo que construyó build, sin volver a construir
    publicar = _job("publish")
    assert "python -m build" not in publicar and "download-artifact" in publicar


def test_los_scripts_de_publicacion_local_ya_no_estan():
    for ruta in (
        "scripts/publish.ps1",
        "scripts/cleanup-release.ps1",
        "scripts/README.md",
    ):
        assert not (RAIZ / ruta).exists(), ruta


def test_deployment_explica_como_publicar():
    texto = (RAIZ / "DEPLOYMENT.md").read_text(encoding="utf-8")
    seccion = texto[texto.index("## Releases") :]
    for clave in ("Trusted Publishing", "publish.yml", "`pypi`"):
        assert clave in seccion, clave
    # El ejemplo usa un tag con el formato que exige publish.yml, no una
    # versión fija que habría que tocar en cada release.
    assert re.search(r"gh release create v\d+\.\d+\.\d+ --target main", seccion)
