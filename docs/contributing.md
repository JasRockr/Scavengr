# Cómo contribuir

Gracias por el interés. Antes de un cambio grande, abre un [issue](https://github.com/JasRockr/Scavengr/issues) para conversarlo: el proyecto está en plena estabilización y el plan de cada fase está en la [auditoría técnica](https://github.com/JasRockr/Scavengr/blob/main/docs/auditoria-tecnica/README.md).

## Entorno

```bash
git clone https://github.com/<tu-usuario>/Scavengr.git
cd Scavengr
```

=== "Windows (PowerShell)"

    ```powershell
    py -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -e ".[dev,postgres,mysql,mssql]"
    pre-commit install
    ```

=== "Windows (cmd)"

    ```bat
    py -m venv .venv
    .venv\Scripts\activate.bat
    pip install -e ".[dev,postgres,mysql,mssql]"
    pre-commit install
    ```

=== "Linux / macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -e ".[dev,postgres,mysql,mssql]"
    pre-commit install
    ```

Necesitas Python 3.11 o superior. Para las pruebas contra bases reales, también Docker (en Windows, Docker Desktop) y Node.js. Los comandos de las secciones siguientes son iguales en las tres consolas.

## Pruebas

```bash
pytest tests -m "not lab" -q                                   # rápidas, con mocks
docker compose -f tests/lab/docker-compose.yml up -d --wait    # laboratorio
npm ci --prefix tests/lab                                      # @dbml/core, una vez
pytest tests/integration -m lab -q                             # contra el laboratorio
```

El laboratorio (`tests/lab`) levanta PostgreSQL 16 en el puerto 5433, MariaDB 10.11 en el 3307 y SQL Server 2022 en el 14333, con esquemas pensados para reproducir los hallazgos de la auditoría. Sus credenciales son públicas y solo sirven para el laboratorio.

Si Docker no está corriendo, las pruebas del laboratorio se marcan como omitidas en lugar de fallar. SQL Server no carga su esquema al arrancar; la primera vez, o después de recrear el contenedor:

```bash
docker compose -f tests/lab/docker-compose.yml exec -T mssql /opt/mssql-tools18/bin/sqlcmd -C -S localhost -U sa -P "Scavengr_Lab_2026!" -i /lab/mssql.sql
```

Las pruebas nuevas van en `tests/unit/` o `tests/integration/`. Las que necesitan el laboratorio llevan el marcador `lab`.

El catálogo (`scavengr/catalog.py`) es un contrato público. Si cambias el modelo, corre `python scripts/esquema_catalogo.py` para regenerar `schemas/catalog/v2.json` y revisa el diff: en v2 caben campos opcionales y códigos nuevos (es extensible); renombrar, quitar o cambiar el tipo de un campo exige v3. `schemas/catalog/v1.json`, el contrato de la 0.5, no se toca: una prueba fija su huella. Los catálogos dorados de `tests/fixtures/catalog/` son la salida real del laboratorio; si una extracción cambia a propósito, se regeneran con `SCAVENGR_REGENERAR_DORADOS=1 pytest tests/integration/lab/test_catalogo_lab.py`.

El clasificador de sensibilidad se mide con el benchmark de `tests/benchmark/`: 1348 columnas sintéticas etiquetadas por lo que contienen, con un protocolo escrito en su README y separadas por concepto en desarrollo y prueba. `python -m tests.benchmark.metricas` da el recall, la precisión en ALTO y en CRÍTICO y los falsos positivos; `--fallos dev` lista los fallos del conjunto de desarrollo, el único que se mira al ajustar reglas. Un trinquete en `tests/unit/test_clasificador_benchmark.py` impide que las métricas bajen. Si cambias `tests/benchmark/conceptos.py`, regenera el CSV con `python -m tests.benchmark.generar`.

### Probar la CLI

`scavengr.cli.main` recibe los argumentos como lista y devuelve el código de salida, así que una prueba de la CLI no necesita abrir otro proceso. Con `capsys` se revisa lo que ve la persona: los resultados en `out` y los avisos y errores en `err`.

```python
from scavengr import cli

def test_validate_avisa_tablas_sin_pk(capsys, tmp_path):
    dbml = tmp_path / "e.dbml"
    dbml.write_text("Table t {\n  a int\n}\n", encoding="utf-8")

    assert cli.main(["validate", "-i", str(dbml)]) == 0
    salida = capsys.readouterr()
    assert "no tiene primary key" in salida.err
    assert "DBML válido" in salida.out
```

Para lo que depende de la consola (codificación, colores), ejecuta `python -m scavengr` en un subproceso con el entorno que quieras reproducir; por ejemplo, `PYTHONIOENCODING=cp1252` simula una salida cp1252 redirigida. Hay ejemplos en `tests/unit/test_cli_salida.py`.

La CLI tiene dos salidas: texto plano sin terminal (lo que leen los scripts y lo que muestran los ejemplos de la documentación) y `rich` en una terminal interactiva. La decisión está en `cli._interactive`. Las pruebas de la salida con `rich` la fuerzan con `monkeypatch.setattr(cli, "_interactive", lambda stream: True)` y comprueban el texto sin los códigos de color; están en `tests/unit/test_cli_visual.py`. Las de `scavengr info` (`tests/unit/test_cli_info.py`) fijan un `PATH` propio, con instalaciones falsas, para no depender de lo que haya instalado en cada equipo. Un cambio en la salida plana rompe scripts de otras personas: mantenla idéntica salvo que el cambio sea intencional y quede en el CHANGELOG.

Para ver la salida con `rich` tal como la ve una persona, ejecuta el comando en una terminal real (Windows Terminal, la terminal de VS Code o la de tu sistema) y compárala con la misma ejecución redirigida:

```bash
scavengr validate -i esquema.dbml           # tablas y paneles
scavengr validate -i esquema.dbml | cat     # texto plano (en PowerShell: > salida.txt)
```

En Windows, una consola clásica en cp1252 se simula en la terminal con `PYTHONLEGACYWINDOWSSTDIO=1`: los marcos pasan a ASCII. `PYTHONIOENCODING` solo cambia la codificación de una salida redirigida; en una terminal real, Python escribe en UTF-8.

## Estilo y revisiones

| Comando | En CI |
| --- | --- |
| `ruff check scavengr tests scripts examples` | Bloquea: pycodestyle (líneas de 88 columnas incluidas), pyflakes, bugbear, pyupgrade y el orden de los imports |
| `ruff format --check scavengr tests scripts examples` | Bloquea: el formato del código |
| `bandit -r scavengr -ll` | Bloquea: problemas de seguridad de severidad media o alta |
| `mypy scavengr` | Bloquea: tipos en modo estricto |
| Consumidor tipado | Bloquea: `tests/typing/consumidor.py` usa solo la fachada y pasa `mypy --strict` con el wheel instalado en un entorno limpio (job `lint`); `tests/unit/test_api_tipada.py` hace lo mismo desde el repositorio |

ruff es el único linter y formateador: `ruff format scavengr tests scripts examples` da formato y `ruff check --fix` ordena los imports. `pre-commit` corre los dos antes de cada commit, con la misma versión que el CI. Los commits que solo cambian el formato (el que reformateó todo el código y el de las anotaciones modernas) están en `.git-blame-ignore-revs`: GitHub lo salta solo en la vista *blame*; en local, `git config blame.ignoreRevsFile .git-blame-ignore-revs`. Las líneas son de 88 caracteres y los docstrings, estilo Google: la [referencia de la API](api/fachada.md) se genera desde ellos.

Eficiencia y recursos: Scavengr corre en la máquina de quien lo usa, a veces sobre bases con miles de tablas, así que cada cambio cuida lo que cuesta.

- **Nada caro al importar.** Leer archivos, parsear YAML o armar reglas se hace al usarse y se guarda en caché (`functools.cache`, imports dentro de la función o `__getattr__` de módulo que comprueba el nombre antes de importar). Quien no usa una función no paga por ella: `scavengr --help` no carga las reglas de clasificación.
- **Costo medido.** Si un cambio puede pesar, el PR trae la medida antes y después: `python -X importtime -c "import scavengr.core.services"`, tiempos con `time.perf_counter` o el tamaño del wheel.
- **Recursos acotados.** Toda entrada tiene límite de tamaño (`scavengr.utils.input_limits`) y nada crece de forma exponencial con ella: sin alias de YAML ni expresiones regulares con retroceso catastrófico. Lo que lea filas de la base (el muestreo opcional de la 0.6.0) llevará límite de filas y de tiempo.

Para reportar una vulnerabilidad no abras un issue: sigue la [política de seguridad](https://github.com/JasRockr/Scavengr/blob/main/SECURITY.md).

## Commits y PR

- Ramas desde `main`: `feat/…`, `fix/…`, `docs/…` o `chore/…`.
- Mensajes con [Conventional Commits](https://www.conventionalcommits.org/es/): `fix(scanner): …`, `docs: …`. Si el cambio corrige un hallazgo de la auditoría, pon su ID al final: `[C2]`.
- Cada arreglo de un hallazgo lleva primero una prueba que falla contra el laboratorio y después el arreglo.
- Para fusionar en `main` tienen que pasar los checks `test`, `lint`, `security` y `docs`.
- Si cambias el comportamiento, actualiza el README, `docs/` y el CHANGELOG en el mismo PR. La plantilla del PR trae la lista de lo que hay que revisar.
- En el CHANGELOG, un hallazgo corregido se cita entre paréntesis: `(C2)`. Si el arreglo es parcial, `(C5 parcial)`. `tests/unit/test_docs_alineadas.py` falla si el README, `docs/guide/` o la página de inicio (`index.html`) siguen anunciando como limitación un hallazgo que el CHANGELOG da por corregido, o si el README y `index.html` no listan los mismos abiertos. En `index.html`, esa lista va en el atributo `data-hallazgos` de la tarjeta "Estado del proyecto".

## Página de inicio

`index.html` es una página estática e independiente de MkDocs, sin fuentes, scripts ni imágenes de terceros: no hace peticiones fuera del sitio. Lo comprueba `tests/unit/test_pagina_inicio.py`. El cambio de tema es lo único que usa JavaScript; sin él, la página queda en el tema oscuro.

Las capturas de la terminal (`assets/capturas/`) y las filas del diccionario son la salida real de Scavengr contra el laboratorio. Se regeneran con un comando, que reemplaza solo los bloques entre `<!-- captura:NOMBRE -->` y `<!-- /captura:NOMBRE -->`:

```bash
docker compose -f tests/lab/docker-compose.yml up -d --wait
python scripts/capturas_pagina.py --instalador
```

Escribe las capturas de la página de inicio y las del README y la documentación: la bienvenida del primer uso y, con `--instalador` (necesita Docker), el modo de prueba de `install/install.sh` en un contenedor Linux fijado por digest.

`tests/integration/lab/test_capturas_pagina.py` falla si las capturas publicadas ya no coinciden con la salida actual: si cambias lo que muestra `extract`, el diccionario, la bienvenida o el instalador, vuelve a correr el script en el mismo PR.

## Instaladores

`install/install.sh` (POSIX sh) e `install/install.ps1` (Windows PowerShell 5.1 y 7, solo ASCII) se prueban en modo de prueba en `tests/unit/test_instalador.py`: `install.sh` en Linux y macOS, `install.ps1` en Windows. El job `installer` del CI los revisa con ShellCheck y PSScriptAnalyzer, y los ejecuta de verdad, instalando y desinstalando, en Linux, macOS y Windows, con pipx y con uv. Para probarlos en local sin tocar tu equipo, usa `--dry-run` (`-DryRun`) y `--from .` (`-From .`).

## Documentación

```bash
pip install -e ".[docs]"
mkdocs serve             # http://127.0.0.1:8000
mkdocs build --strict    # el mismo chequeo que el CI
```

La referencia de la API sale de los docstrings (estilo Google). Si un docstring documenta un parámetro que la firma no tiene, `--strict` falla. El sitio se publica solo al fusionar en `main`; el detalle está en [DEPLOYMENT.md](https://github.com/JasRockr/Scavengr/blob/main/DEPLOYMENT.md).

## Reportar un error

Abre un [issue](https://github.com/JasRockr/Scavengr/issues) con los pasos para reproducirlo, lo que esperabas, lo que pasó, el motor de base de datos y la salida de `scavengr info` (versión de Scavengr y de Python, sistema, drivers e instalación; no muestra contraseñas ni el contenido de tus `.env`). No pegues credenciales ni datos reales. Si es una vulnerabilidad, no abras un issue: sigue la [política de seguridad](https://github.com/JasRockr/Scavengr/blob/main/SECURITY.md).
