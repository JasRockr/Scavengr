"""Regenera las capturas de la página de inicio (index.html) contra el laboratorio.

Las capturas son la salida real de la CLI, nunca inventada:

- assets/capturas/extract.svg: ``scavengr extract`` contra PostgreSQL con el usuario de
  solo lectura, como se ve en una terminal interactiva.
- assets/capturas/seguridad.svg: ``scavengr extract`` contra SQL Server con ``sa``, que
  termina con el aviso de seguridad.
- La tabla del diccionario de index.html: filas reales de ``scavengr dictionary``.
- assets/capturas/bienvenida.svg: la bienvenida del primer uso, seguida de ``scavengr
  validate`` (para el README y la documentación, a 80 columnas). El título lleva la
  versión del último corte del CHANGELOG (la publicada o la que se prepara), no la de
  desarrollo de cada commit.

Con ``--instalador`` (necesita Docker) escribe además assets/capturas/instalador.svg: el
modo de prueba de ``install/install.sh`` en un contenedor fijado por digest, con un
usuario sin privilegios y pipx en una versión fija, para que la captura no cambie de un
equipo a otro.

En index.html, cada bloque generado va entre ``<!-- captura:NOMBRE -->`` y
``<!-- /captura:NOMBRE -->``; el script reemplaza solo eso.

Uso (con el laboratorio levantado y ``pip install -e ".[postgres,mssql]"``)::

    docker compose -f tests/lab/docker-compose.yml up -d --wait
    python scripts/capturas_pagina.py

``--raiz RUTA`` escribe en otra copia del repositorio (lo usa la prueba que comprueba
que las capturas publicadas están al día).
"""

import argparse
import contextlib
import html
import io
import json
import os
import re
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
ANCHO = 64  # columnas de la terminal capturada: legible en la columna de la página
ANCHO_README = 80  # las del README y la documentación tienen más espacio

# El contenedor del instalador: imagen y pipx fijos, para que la captura sea
# reproducible
IMAGEN_INSTALADOR = (
    "python@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e"
)
PIPX_INSTALADOR = "1.21.3"
# Contra PyPI, como lo ejecuta cualquiera: la captura muestra la versión publicada
ORDEN_INSTALADOR = "sh install.sh --dry-run --engines postgres,mssql"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

# Credenciales públicas del laboratorio (las de tests/lab/docker-compose.yml)
PG_LECTOR = {
    "DB_TYPE": "postgresql",
    "DB_HOST": "localhost",
    "DB_PORT": "5433",
    "DB_NAME": "scv",
    "DB_USER": "lector",
    "DB_PASSWORD": "Lect0r!;x=1",
}
MSSQL_SA = {
    "DB_TYPE": "mssql",
    "DB_HOST": "localhost",
    "DB_PORT": "14333",
    "DB_NAME": "scv",
    "DB_USER": "sa",
    "DB_PASSWORD": "Scavengr_Lab_2026!",
    "DB_TRUST_SERVER_CERTIFICATE": "yes",
}

# Filas del diccionario que muestra la página, en este orden
FILAS = [
    ("rrhh.clientes", "Religion"),
    ("rrhh.clientes", "eps"),
    ("public.clientes", "tarjeta_credito"),
    ("public.clientes", "email"),
    ("rrhh.empleados", "numeroDocumento"),
    ("ventas.pedidos", "total"),
]
CLASE_NIVEL = {"CRÍTICO": "crit", "ALTO": "alto", "MEDIO": "medio", "BAJO": "bajo"}


def _plantilla_svg() -> str:
    """La plantilla SVG de rich sin fuentes de terceros: solo las monoespaciadas del
    sistema."""
    from rich._export_format import CONSOLE_SVG_FORMAT

    sin_fuentes = re.sub(
        r"@font-face \{\{.*?\}\}\s*", "", CONSOLE_SVG_FORMAT, flags=re.S
    )
    # Sin la ventana de rich (puntos y título): la página ya dibuja la suya. Sí con el
    # fondo del terminal, para que se lea igual en el README (GitHub y PyPI en tema
    # claro)
    sin_fuentes = sin_fuentes.replace(
        "{chrome}",
        '<rect fill="#12161B" x="0" y="0" width="{width}" height="{height}" rx="8"/>',
    )
    return sin_fuentes.replace(
        "font-family: Fira Code, monospace;",
        'font-family: ui-monospace, "Cascadia Mono", "SF Mono", Menlo, Consolas, '
        '"DejaVu Sans Mono", monospace;',
    ).replace("font-family: arial;", "font-family: system-ui, sans-serif;")


def _tema() -> object:
    from rich.terminal_theme import TerminalTheme

    # El terminal oscuro del diseño de la página: fondo #12161B y texto #C9D1D9
    return TerminalTheme(
        (0x12, 0x16, 0x1B),
        (0xC9, 0xD1, 0xD9),
        [
            (0x12, 0x16, 0x1B),
            (0xFF, 0x7B, 0x72),
            (0x7E, 0xE2, 0xA8),
            (0xF2, 0xA3, 0x3A),
            (0x79, 0xC0, 0xFF),
            (0xD2, 0xA8, 0xFF),
            (0x56, 0xD4, 0xDD),
            (0xC9, 0xD1, 0xD9),
        ],
        [
            (0x6E, 0x76, 0x81),
            (0xFF, 0xA1, 0x98),
            (0x56, 0xD3, 0x64),
            (0xFF, 0xC1, 0x6B),
            (0xA5, 0xD6, 0xFF),
            (0xE2, 0xC5, 0xFF),
            (0x76, 0xE3, 0xEA),
            (0xF0, 0xF6, 0xFC),
        ],
    )


class _Terminal(io.TextIOWrapper):
    """Un stream que se presenta como terminal interactiva."""

    def isatty(self) -> bool:
        return True


@contextlib.contextmanager
def _entorno(
    carpeta: Path, ancho: int = ANCHO, bienvenida: bool = False
) -> Iterator[None]:
    """Entorno limpio: sin variables DB_* ni .env ajenos, y la carpeta de trabajo
    propia.

    Sin ``bienvenida``, la del primer uso no sale; con ella, sale (carpeta de
    configuración vacía).
    """
    antes, cwd = dict(os.environ), os.getcwd()
    for clave in [
        k for k in os.environ if k.startswith("DB_") or k in ("NO_COLOR", "FORCE_COLOR")
    ]:
        del os.environ[clave]
    os.environ.update(
        HOME=str(carpeta),
        USERPROFILE=str(carpeta),
        COLUMNS=str(ancho),
        COLORTERM="truecolor",
        SCAVENGR_CACHE_DIR=str(carpeta / "cache"),
        SCAVENGR_NO_WELCOME="1",
        SCAVENGR_CONFIG_DIR=str(carpeta / "config"),
    )
    if bienvenida:
        del os.environ["SCAVENGR_NO_WELCOME"]
        os.environ["SCAVENGR_CONFIG_DIR"] = str(carpeta / "config-primer-uso")
    os.chdir(carpeta)
    try:
        yield
    finally:
        os.chdir(cwd)
        os.environ.clear()
        os.environ.update(antes)


def _ejecutar(
    argv: list[str], carpeta: Path, ancho: int = ANCHO, bienvenida: bool = False
) -> str:
    """Ejecuta la CLI como en una terminal interactiva y devuelve su salida con color.

    stdout y stderr van al mismo stream, así queda el orden real. El indicador de
    progreso se apaga: en una terminal se borra al terminar y no forma parte del
    resultado.
    """
    from rich.color import ColorSystem
    from rich.console import Console as RichConsole

    from scavengr import cli

    crudo = io.BytesIO()
    terminal = _Terminal(crudo, encoding="utf-8", newline="\n", write_through=True)

    @contextlib.contextmanager
    def sin_progreso(self, message):  # noqa: ARG001 - misma firma que Console.status
        yield lambda _paso: None

    release = _version_publicada()

    salida, errores = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = terminal
    try:
        # Una terminal moderna (como Windows Terminal o la de Linux y macOS): así la
        # captura es la misma en cualquier sistema donde se genere
        with (
            _entorno(carpeta, ancho, bienvenida),
            mock.patch.object(cli, "__version__", release),
            mock.patch.object(cli, "_interactive", lambda stream: True),
            mock.patch.object(cli.Console, "status", sin_progreso),
            mock.patch("rich.console.detect_legacy_windows", return_value=False),
            mock.patch.object(
                RichConsole, "_detect_color_system", return_value=ColorSystem.TRUECOLOR
            ),
        ):
            codigo = cli.main(argv)
    finally:
        sys.stdout, sys.stderr = salida, errores
    if codigo != 0:
        raise SystemExit(
            f"scavengr {' '.join(argv)} terminó con código "
            f"{codigo}:\n{crudo.getvalue().decode()}"
        )
    return crudo.getvalue().decode("utf-8")


def _svg(comando: str, salida: str, titulo: str, ancho: int = ANCHO) -> tuple[str, str]:
    """La captura en SVG y su transcripción en texto plano (para el atributo alt)."""
    from rich.console import Console
    from rich.text import Text

    consola = Console(
        record=True,
        width=ancho,
        file=io.StringIO(),
        force_terminal=True,
        color_system="truecolor",
    )
    consola.print(Text.assemble(("$ ", "bold #F2A33A"), (comando, "bold")))
    consola.print(Text.from_ansi(salida.rstrip("\n")))
    svg = consola.export_svg(title=titulo, theme=_tema(), code_format=_plantilla_svg())
    # rich reserva 40 px arriba para su ventana; sin ella, se recorta ese espacio
    svg = re.sub(
        r'viewBox="0 0 ([\d.]+) ([\d.]+)"',
        lambda m: (
            f'viewBox="0 30 {float(m.group(1)):.0f} {float(m.group(2)) - 30:.0f}"'
        ),
        svg,
        count=1,
    )
    transcripcion = f"$ {comando}\n{ANSI.sub('', salida).rstrip()}"
    return svg, transcripcion


def _img(
    ruta: str, svg: str, transcripcion: str, clase: str, diferir: bool = True
) -> str:
    ancho, alto = re.search(r'viewBox="0 [\d.]+ ([\d.]+) ([\d.]+)"', svg).groups()
    alt = html.escape(f"Salida real de la terminal: {transcripcion}", quote=True)
    carga = "eager" if diferir is False else "lazy"
    return (
        f'<img class="{clase}" src="{ruta}" width="{round(float(ancho))}" '
        f'height="{round(float(alto))}" alt="{alt}" loading="{carga}" decoding="async">'
    )


def _filas_diccionario(entradas: list[dict]) -> str:
    por_columna = {(e["TABLA"], e["NOMBRE_DATO"]): e for e in entradas}
    lineas = []
    for tabla, columna in FILAS:
        entrada = por_columna[(tabla, columna)]
        nivel = entrada["SENSIBILIDAD"]
        lineas.append(
            f"<tr><td>{html.escape(tabla)}</td><td>{html.escape(columna)}</td>"
            f'<td class="tenue">{html.escape(entrada["TIPO_DE_DATO"])}</td>'
            '<td><span class="nivel '
            f'{CLASE_NIVEL[nivel]}">{html.escape(nivel)}</span></td></tr>'
        )
    return "\n".join(lineas)


def _driver_odbc() -> str:
    import pyodbc

    drivers = sorted(
        d for d in pyodbc.drivers() if d.startswith("ODBC Driver") and "SQL Server" in d
    )
    if not drivers:
        raise SystemExit("No hay un driver ODBC de SQL Server instalado")
    return drivers[-1]


def _instalador() -> str:
    """El modo de prueba de install.sh en un contenedor Linux, como en una terminal."""
    import subprocess  # nosec B404 - solo docker, con argumentos fijos

    guion = (
        f"pip install -q --root-user-action=ignore pipx=={PIPX_INSTALADOR} >/dev/null "
        "2>&1 && "
        "useradd -m ana && cp /instalador/install.sh /home/ana/ && "
        # script da una terminal (pty): el instalador usa sus colores
        f"su ana -c 'cd ~ && stty cols {ANCHO_README} 2>/dev/null; "
        f'script -qec "{ORDEN_INSTALADOR}" /dev/null\''
    )
    # El instalador consulta PyPI: un fallo de red pasajero se reintenta una vez
    for intento in range(2):
        r = subprocess.run(  # nosec B603 B607
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{REPO / 'install'}:/instalador:ro",
                IMAGEN_INSTALADOR,
                "sh",
                "-c",
                guion,
            ],
            capture_output=True,
            timeout=600,
        )
        salida = r.stdout.decode("utf-8").replace("\r\n", "\n")
        sin_pypi = "No pude consultar la versión publicada en PyPI" in salida
        if r.returncode == 0 or not sin_pypi or intento == 1:
            break
    if r.returncode != 0:
        raise SystemExit(
            "El instalador terminó con código "
            f"{r.returncode}:\n{salida}{r.stderr.decode()}"
        )
    return salida


def _version_publicada() -> str:
    """La versión del último corte del CHANGELOG: la publicada o la que se prepara.

    La de setuptools-scm cambia en cada commit (0.0.5.dev104+g…) y, después de publicar,
    adivina la siguiente (0.0.6.dev0), que todavía no existe.
    """
    changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    corte = re.search(r"^## \[(\d+(?:\.\d+)+)\]", changelog, re.M)
    if not corte:
        raise SystemExit("El CHANGELOG no tiene ninguna versión cortada")
    return corte.group(1)


def _reemplazar(texto: str, nombre: str, contenido: str) -> str:
    patron = re.compile(
        rf"(<!-- captura:{nombre} -->)(.*?)(<!-- /captura:{nombre} -->)", re.S
    )
    if not patron.search(texto):
        raise SystemExit(f"index.html no tiene el bloque captura:{nombre}")
    return patron.sub(lambda m: f"{m.group(1)}\n{contenido}\n{m.group(3)}", texto)


def _escribir(ruta: Path, texto: str) -> None:
    """Escribe de una vez: a un temporal y lo reemplaza. Un archivo nunca queda a
    medio escribir, y en Windows funciona aunque otro proceso (un indexador, el
    antivirus) lo tenga abierto o mapeado: truncarlo en el sitio falla con EINVAL."""
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_text(texto, encoding="utf-8", newline="\n")
    os.replace(temporal, ruta)


def main(argv: list[str] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--raiz", type=Path, default=REPO, help="Copia del repositorio donde escribir"
    )
    parser.add_argument(
        "--instalador",
        action="store_true",
        help="También la captura del instalador (necesita Docker)",
    )
    opciones = parser.parse_args(argv)
    raiz = opciones.raiz

    with tempfile.TemporaryDirectory() as tmp:
        carpeta = Path(tmp)
        (carpeta / "pg.env").write_text(
            "".join(f"{k}='{v}'\n" for k, v in PG_LECTOR.items()), encoding="utf-8"
        )
        mssql = {**MSSQL_SA, "DB_DRIVER": _driver_odbc()}
        (carpeta / "sa.env").write_text(
            "".join(f"{k}='{v}'\n" for k, v in mssql.items()), encoding="utf-8"
        )

        comando = "scavengr extract --env-file pg.env -o esquema.dbml"
        extract_svg, extract_txt = _svg(
            comando, _ejecutar(comando.split()[1:], carpeta), "scavengr extract"
        )
        comando = "scavengr extract --env-file sa.env -o sqlserver.dbml"
        seguridad_svg, seguridad_txt = _svg(
            comando, _ejecutar(comando.split()[1:], carpeta), "scavengr extract"
        )

        _ejecutar(
            ["dictionary", "-i", "esquema.dbml", "-o", "diccionario.json"], carpeta
        )

        comando = "scavengr validate -i esquema.dbml"
        bienvenida_svg, _ = _svg(
            comando,
            _ejecutar(comando.split()[1:], carpeta, ANCHO_README, bienvenida=True),
            "scavengr: primer uso",
            ANCHO_README,
        )
        entradas = json.loads(
            (carpeta / "diccionario.json").read_text(encoding="utf-8")
        )

    capturas = raiz / "assets" / "capturas"
    capturas.mkdir(parents=True, exist_ok=True)
    _escribir(capturas / "extract.svg", extract_svg)
    _escribir(capturas / "seguridad.svg", seguridad_svg)
    _escribir(capturas / "bienvenida.svg", bienvenida_svg)
    if opciones.instalador:
        instalador_svg, _ = _svg(
            ORDEN_INSTALADOR, _instalador(), "instalador", ANCHO_README
        )
        _escribir(capturas / "instalador.svg", instalador_svg)

    indice = raiz / "index.html"
    texto = indice.read_text(encoding="utf-8")
    texto = _reemplazar(
        texto,
        "extract",
        _img(
            "assets/capturas/extract.svg",
            extract_svg,
            extract_txt,
            "captura",
            diferir=False,
        ),
    )
    texto = _reemplazar(
        texto,
        "seguridad",
        _img("assets/capturas/seguridad.svg", seguridad_svg, seguridad_txt, "captura"),
    )
    texto = _reemplazar(texto, "diccionario", _filas_diccionario(entradas))
    _escribir(indice, texto)
    print(f"Capturas escritas en {capturas} y {indice}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
