# Scavengr

[![CI](https://github.com/JasRockr/Scavengr/actions/workflows/ci.yml/badge.svg)](https://github.com/JasRockr/Scavengr/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/scavengr.svg)](https://pypi.org/project/scavengr/)
[![Documentación](https://img.shields.io/badge/docs-scavengr.jsonrivera.dev-F2A33A.svg)](https://scavengr.jsonrivera.dev/docs/)
![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)
[![Licencia](https://img.shields.io/github/license/JasRockr/Scavengr.svg)](https://github.com/JasRockr/Scavengr/blob/main/LICENSE)

> _"Descubre lo que tus bases esconden."_

Scavengr es una herramienta de línea de comandos que lee los metadatos de una base de datos (PostgreSQL, MySQL/MariaDB o SQL Server) y genera un archivo DBML, un diccionario de datos con la sensibilidad de cada columna y un informe de calidad del esquema.

Sitio: [scavengr.jsonrivera.dev](https://scavengr.jsonrivera.dev/) · Documentación completa, con la referencia de la API: [scavengr.jsonrivera.dev/docs](https://scavengr.jsonrivera.dev/docs/).

### Así se ve

`scavengr extract` contra el PostgreSQL del laboratorio, con un usuario de solo lectura, en una terminal:

![Salida de scavengr extract: sesión de solo lectura y el resumen con 9 tablas, 38 columnas, 4 relaciones y 2 índices](https://scavengr.jsonrivera.dev/assets/capturas/extract.svg)

Con un usuario que puede escribir en SQL Server, que no tiene modo de solo lectura, la salida termina con un aviso de seguridad:

![Salida de scavengr extract contra SQL Server con el usuario sa: termina con un aviso de seguridad porque el usuario puede escribir en la base](https://scavengr.jsonrivera.dev/assets/capturas/seguridad.svg)

Son salidas reales de la CLI, que `scripts/capturas_pagina.py` regenera contra el laboratorio, como las del instalador y la bienvenida más abajo. Al redirigir la salida (o con `NO_COLOR`), la CLI escribe lo mismo en texto plano, una línea por mensaje.

## Estado del proyecto

Scavengr está en alfa. En octubre de 2026 hice una [auditoría técnica](https://github.com/JasRockr/Scavengr/blob/main/docs/auditoria-tecnica/README.md) con un laboratorio de bases reales y encontré fallos que daban resultados incorrectos sin avisar. La versión actual, la 0.5.0, los corrige, cada uno con una prueba contra bases reales, y convierte a Scavengr en una librería: los metadatos en un contrato versionado (`scavengr.catalog/v1`), leídos con SQLAlchemy y usables desde Python con `import scavengr as sg`. Ahora está en curso la Fase 2 (0.6.0): reglas de clasificación configurables, confianza y explicación de cada clasificación, y muestreo opcional de valores. El detalle está en el [CHANGELOG](https://github.com/JasRockr/Scavengr/blob/main/CHANGELOG.md). Sigue abierto:

- **Clasificación de sensibilidad:** se decide por los nombres, sin leer los datos, con un vocabulario fijo que trae Scavengr (paquetes de reglas en YAML): un nombre que el vocabulario no reconoce queda en BAJO. Las reglas configurables y el muestreo opcional de valores llegan en la 0.6.0, con la Fase 2 (C5). Las citas legales de cada categoría y sus fuentes están en [Fuentes legales](https://scavengr.jsonrivera.dev/docs/legal/fuentes/).

## Instalación

Necesitas Python 3.11 o superior. El instalador revisa el equipo, te pregunta qué motores vas a usar, te muestra un plan y solo después instala, aislado con [uv](https://docs.astral.sh/uv/) o [pipx](https://pipx.pypa.io/). No pide permisos de administrador ni envía datos.

```bash
# Linux y macOS
curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh
```

```powershell
# Windows (PowerShell)
irm https://scavengr.jsonrivera.dev/install.ps1 | iex
```

![El instalador en modo de prueba: revisa el equipo (Python 3.14 y pipx), muestra el plan (instalar Scavengr con pipx con los drivers de PostgreSQL y SQL Server, agregar la carpeta del comando al PATH y mostrar scavengr info) y termina sin cambiar nada](https://scavengr.jsonrivera.dev/assets/capturas/instalador.svg)

El instalador solo instala la 0.0.5 o una posterior, la primera con las correcciones de la auditoría; con `--from git+https://github.com/JasRockr/Scavengr` instala desde el código. Sus opciones (`--dry-run`, `--engines`, `--yes`…), cómo revisarlo antes de ejecutarlo y su huella SHA-256 están en [Instalación](https://scavengr.jsonrivera.dev/docs/guide/installation/). También desinstala, sin dejar restos y sin tocar tus `.env`: `--uninstall` (`-Uninstall` en Windows); ver [Desinstalar](https://scavengr.jsonrivera.dev/docs/guide/installation/#desinstalar).

Las alternativas, de más a menos cercana al instalador:

```bash
# pipx o uv: el mismo resultado aislado, sin ejecutar un script descargado
pipx install "scavengr[postgres]"          # o: uv tool install "scavengr[postgres]"

# pip en un entorno virtual: para usar Scavengr como librería
pip install "scavengr[postgres]"           # mysql, mssql o all-db para otros motores

# desde el código, para contribuir o probar main
git clone https://github.com/JasRockr/Scavengr.git && cd Scavengr
pip install -e ".[dev,postgres,mysql,mssql]"
```

Sin extra, Scavengr no trae drivers: `postgres` (psycopg2-binary), `mysql` (mysql-connector-python), `mssql` (pyodbc) o `all-db`. Las versiones anteriores a la 0.0.5 no tienen las correcciones de la auditoría y fijan una versión vulnerable de `python-dotenv`: si tienes una, actualízala.

Para SQL Server también necesitas un [driver ODBC de Microsoft](https://learn.microsoft.com/es-es/sql/connect/odbc/download-odbc-driver-for-sql-server) instalado en el sistema; el instalador lo revisa.

### El primer uso

La primera vez que usas Scavengr en una terminal, antes del comando sale una bienvenida con los pasos para empezar y qué hace con la base. Sale una sola vez, nunca sin terminal (scripts, CI), y `SCAVENGR_NO_WELCOME=1` la omite:

![La bienvenida del primer uso: el nombre de Scavengr, los pasos init, extract e info, qué lee de la base y los drivers instalados; después, la salida normal de scavengr validate](https://scavengr.jsonrivera.dev/assets/capturas/bienvenida.svg)

## Configuración

Scavengr lee la conexión de variables de entorno o de archivos `.env`. Para crear uno con la plantilla:

```bash
scavengr init            # crea .env en el directorio actual
scavengr init --global   # crea ~/.scavengr.env
```

`init` escribe la misma plantilla que [`.env.example`](https://github.com/JasRockr/Scavengr/blob/main/.env.example): cada variable con lo que hace y su valor por defecto, las opcionales comentadas.

| Variable | Obligatoria | Para qué sirve |
| --- | --- | --- |
| `DB_TYPE` | Sí | `postgresql`, `mysql` o `mssql` |
| `DB_HOST` | Sí | Servidor |
| `DB_NAME` | Sí | Base de datos |
| `DB_USER` | Sí | Usuario |
| `DB_PASSWORD` | Sí | Contraseña |
| `DB_PORT` | No | Puerto (5432, 3306 o 1433 por defecto) |
| `DB_DRIVER` | No | Driver ODBC de SQL Server (`SQL Server` por defecto) |
| `DB_ENCRYPT` | No | Cifrado en SQL Server: `yes`, `no` o `strict`. Sin definir, decide el driver |
| `DB_TRUST_SERVER_CERTIFICATE` | No | En SQL Server, `yes` acepta un certificado autofirmado. Sin definir, decide el driver |
| `SOURCE_SYSTEM_NAME` | No | Nombre del sistema: el `Project` del DBML y el sistema origen del diccionario |
| `OUTPUT_FILE_PREFIX` | No | Prefijo del archivo que genera `extract` sin `-o` (`diccionario_datos` por defecto) |

Las variables de la consola (`SCAVENGR_CACHE_DIR`, `SCAVENGR_NO_WELCOME`, `NO_COLOR`…) no van en un `.env`: escritas ahí no tienen efecto. Van en tu perfil o antes del comando; están en [Configuración](https://scavengr.jsonrivera.dev/docs/guide/configuration/#variables-de-la-consola-no-van-en-un-env).

Con `--env-file` se lee solo ese archivo; las variables del proceso completan lo que no defina. Sin `--env-file`, cada variable sale del primer nivel que la tenga: variables del proceso, `.env.local`, `.env` (los dos del directorio actual) y `~/.scavengr.env`. `extract` muestra qué archivos cargó.

## Uso

```bash
scavengr extract -o esquema.dbml                     # lee la base y genera el DBML
scavengr extract -o esquema.json                     # o el catálogo en JSON
scavengr validate -i esquema.dbml                    # revisa el DBML (o el JSON)
scavengr dictionary -i esquema.dbml -o dicc.xlsx     # diccionario de datos
scavengr report -i esquema.dbml -o informe.xlsx      # informe de calidad
scavengr info                                        # versión, drivers y entorno
```

Cada comando dice qué hizo y termina con código 0 si salió bien o 1 si no. Los avisos y errores van a la salida de errores. En una terminal, los resúmenes salen en tablas y los avisos en paneles; al redirigir la salida (o con `NO_COLOR`), es texto plano, una línea por mensaje, como en este ejemplo:

```text
$ scavengr extract -o esquema.dbml
Configuración cargada desde: C:\proyectos\mi-bd\.env
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
DBML generado: esquema.dbml (9 tablas, 38 columnas, 4 relaciones, 4,861 bytes)

$ scavengr validate -i esquema.dbml
Aviso: Tabla 'public.eventos' no tiene primary key definida
Aviso: Tabla 'public.eventos_2026' no tiene primary key definida
Aviso: Tabla 'ventas.items_hist' no tiene primary key definida
DBML válido: esquema.dbml (9 tablas, 4 relaciones)
3 advertencias encontradas (3 tablas sin PK)
```

`scavengr <comando> --help` muestra las opciones de cada comando, y `scavengr --verbose <comando>` muestra el detalle de cada paso. Con `NO_COLOR=1` la salida va sin colores y en texto plano. Si algo no funciona como esperas, empieza por `scavengr info`: dice qué versión corre, desde qué entorno, qué dependencias y drivers faltan, y si hay otra instalación de Scavengr en el `PATH` que pueda confundirte. La guía [Primeros pasos](https://scavengr.jsonrivera.dev/docs/guide/quickstart/) muestra la salida de cada comando, cómo definir las variables en PowerShell, cmd o bash, y cómo probar todo contra el laboratorio de Docker sin una base propia.

### `extract`

Lee tablas, columnas, tipos, PK, FK e índices, y escribe un archivo DBML que se puede abrir en [dbdiagram.io](https://dbdiagram.io).

| Opción | Qué hace |
| --- | --- |
| `-o`, `--output` | Archivo de salida: el DBML o, si termina en `.json`, el catálogo en JSON. Sin esta opción usa `<OUTPUT_FILE_PREFIX>_extracted.dbml` |
| `--env-file` | Archivo `.env` que quieres usar; con él no se leen los otros `.env` |
| `--cache` | Guarda los metadatos en la caché del usuario y los reutiliza durante 24 horas |
| `--force-refresh` | Con `--cache`, descarta lo guardado y vuelve a leer la base |

Con `-o esquema.json`, `extract` escribe el catálogo: los mismos metadatos en JSON con un contrato versionado (`scavengr.catalog/v2`, con la sensibilidad sugerida de cada columna), para que los lea otro programa, sin nada fuera. Desde Python, `sg.scan` lo devuelve (ver [Desde Python](#desde-python)). El DBML lo lleva incrustado al final, en un comentario, así que `sg.load` vuelve de un DBML al catálogo sin pérdida; un DBML de otra herramienta también se lee, con avisos de lo que no trae. Ver [Catálogo](https://scavengr.jsonrivera.dev/docs/guide/catalog/).

La caché vive en la carpeta de caché del usuario (`%LOCALAPPDATA%\Scavengr\Cache` en Windows, `~/.cache/scavengr` en Linux, `~/Library/Caches/Scavengr` en macOS; `SCAVENGR_CACHE_DIR` la cambia). Guarda en JSON solo la estructura de la base, nunca valores de las filas ni contraseñas, con una entrada por tipo, host, puerto, base y usuario. Lo vencido se borra solo; `scavengr cache info` muestra qué hay y `scavengr cache clear` lo borra.

### `validate`

Revisa el archivo con la gramática completa de DBML (con [pydbml](https://pypi.org/project/pydbml/)) y da la línea y la columna de un error de sintaxis. Después informa todos los problemas de una vez: tablas o columnas repetidas, tablas sin columnas, índices vacíos o con columnas que no existen, y relaciones hacia tablas o columnas que no existen o de una columna hacia sí misma. Coincide con el parser oficial (`@dbml/core`) en un corpus de archivos válidos e inválidos. El esquema vacío y las tablas sin PK son advertencias, porque el archivo sigue siendo DBML válido. Con `-i esquema.json`, revisa el catálogo contra el contrato `scavengr.catalog/v1` y advierte las tablas sin PK y lo que el catálogo no vio.

### `dictionary`

Genera una fila por columna con 21 campos: `TABLA`, `NOMBRE_DATO`, `TIPO_DE_DATO`, `LONGITUD`, `DESCRIPCION`, `REGEX`, `MASCARA`, `CRITERIOS_CALIDAD`, `TABLA_MAESTRA`, `CAMPO_MAESTRO`, `TIPO_RELACION`, `ES_MAESTRA`, `ES_PK`, `ES_NULLABLE`, `EJEMPLOS_VALIDOS`, `FUENTE_CAPTURA`, `MODULO`, `SENSIBILIDAD`, `CONFIANZA`, `EXPLICACION_SENSIBILIDAD` y `OBSERVACIONES`.

La sensibilidad va de `BAJO` a `CRÍTICO` (`BAJO`, `MEDIO`, `ALTO`, `CRÍTICO`) y se decide por el nombre de la columna y el de su tabla; Scavengr no lee los datos. Cada una lleva su confianza (alta, media o baja) y la explicación de por qué; una confianza baja (un nombre que no se entiende) conviene revisarla a mano. Puedes sumar reglas propias en YAML (términos de tu dominio, categorías, términos que en tu base no son sensibles) con `--rules` o `SCAVENGR_RULES`; ver [Reglas de clasificación](https://scavengr.jsonrivera.dev/docs/guide/rules/). Con `extract --sample` (apagado por defecto), Scavengr lee hasta 1000 filas por tabla y cuenta cuántos valores tienen forma de tarjeta, NIT, correo, cédula o teléfono: sube el nivel o la confianza y guarda solo los conteos, nunca los valores ([Muestreo de valores](https://scavengr.jsonrivera.dev/docs/guide/commands/#muestreo-de-valores)).

`dictionary` y `report` leen el DBML de `extract` o su catálogo JSON (`-i esquema.json`); dan lo mismo. En el diccionario, `OBSERVACIONES` dice además en qué índices está cada columna y el comentario de su tabla, y el valor por defecto va tal como lo da el motor. Repiten los avisos del catálogo que afectan su salida, como los valores por defecto que el usuario no puede ver.

El formato sale de la extensión de `-o` (`.xlsx`, `.csv` o `.json`), o lo fijas con `-f excel|csv|json`. El CSV va con BOM para que Excel lea bien los acentos; el JSON, sin BOM. Ningún nombre ni comentario de la base o del DBML se guarda como fórmula: en Excel va como texto y en CSV, con un apóstrofo delante si empieza con `=`, `+`, `-` o `@`, y se avisa.

### `report`

Genera un informe con el resumen del esquema, una puntuación de calidad (completitud, integridad referencial, consistencia de nombres y documentación), la distribución de tipos, las relaciones, la sensibilidad y recomendaciones.

Con `-o informe.xlsx` sale un Excel de 6 hojas: Resumen General, Calidad de Datos, Tipos de Datos, Seguridad, Recomendaciones y Estructura (el tipo, el comentario y los índices de cada tabla). Con `-o informe.json` sale JSON. Con otra extensión, el comando falla sin escribir nada.

### `init`

Crea el archivo `.env` con la plantilla. Si ya existe, pregunta antes de sobrescribirlo.

### `info`

Muestra la versión de Scavengr y de Python, los drivers instalados de cada motor (o la orden para instalar el que falte, con el gestor que instaló Scavengr), qué archivos `.env` se cargarían (nunca su contenido), la carpeta de la caché y los enlaces a la documentación. Avisa, sin tocar nada, de otras instalaciones de Scavengr en el `PATH`. Sirve para revisar el entorno o adjuntarlo a un reporte.

### Desde Python

La fachada `import scavengr as sg` hace lo mismo que la CLI, una función por paso. El paquete trae sus tipos (`py.typed`):

```python
import scavengr as sg

catalogo = sg.scan(env_file="lector.env")   # o una URL de SQLAlchemy, un Engine o nada
for aviso in catalogo.warnings:
    print(aviso.code, aviso.message)
sg.export(catalogo, "esquema.dbml")         # o .json
sg.dictionary(catalogo, "diccionario.xlsx")
sg.report(catalogo, "informe.json")
otro = sg.load("esquema.dbml")              # DBML o JSON
```

Los errores se lanzan como `sg.ScavengrError` (con subclases como `sg.ConnectionFailed` o `sg.InvalidDBML`), y los riesgos de la conexión, como un usuario de SQL Server que puede escribir, se avisan con `sg.ScavengrSecurityWarning`. Ver [Usar Scavengr desde Python](https://scavengr.jsonrivera.dev/docs/guide/library/).

## Permisos en la base de datos

Scavengr solo ejecuta consultas de lectura sobre el catálogo del motor. En PostgreSQL y MySQL/MariaDB abre la sesión en modo de solo lectura, así que no puede escribir aunque el usuario tenga permisos. SQL Server no tiene ese modo: si el usuario puede escribir, `extract` lo avisa. En cualquier motor, lo recomendable es un usuario sin permisos de escritura.

Un usuario con solo `SELECT` ve las mismas tablas, PK y FK que el dueño: en PostgreSQL se leen del catálogo (`pg_constraint`), que no las oculta. Si algo no se puede ver, `extract` lo dice con un aviso; por ejemplo, en SQL Server, sin el permiso `VIEW DEFINITION` no se ven los valores por defecto de las columnas.

## Desarrollo

```bash
git clone https://github.com/JasRockr/Scavengr.git
cd Scavengr
python -m venv .venv
# PowerShell: .venv\Scripts\Activate.ps1   cmd: .venv\Scripts\activate.bat   Linux/macOS: source .venv/bin/activate
pip install -e ".[dev,postgres,mysql,mssql]"
pre-commit install
```

| Comando | Qué hace |
| --- | --- |
| `pytest tests -m "not lab" -q` | Pruebas rápidas, con mocks |
| `docker compose -f tests/lab/docker-compose.yml up -d --wait` | Levanta el laboratorio: PostgreSQL 16, MariaDB 10.11 y SQL Server 2022 |
| `npm ci --prefix tests/lab` | Instala `@dbml/core`, el parser oficial de DBML (una vez) |
| `pytest tests/integration -m lab -q` | Pruebas contra el laboratorio |
| `ruff check scavengr tests scripts examples` | pycodestyle, pyflakes, bugbear, pyupgrade y el orden de los imports, con líneas de 88 columnas. Bloquea en CI |
| `ruff format scavengr tests scripts` | Da formato al código (88 columnas); en CI, `--check` bloquea |
| `bandit -r scavengr -ll` | Problemas de seguridad de severidad media o alta. Bloquea en CI |
| `mypy scavengr` | Tipos, en modo estricto. Bloquea en CI |
| `mkdocs build --strict` | Arma la documentación y falla ante cualquier aviso. Requiere el extra `docs` |
| `python scripts/capturas_pagina.py --instalador` | Regenera las capturas (`index.html`, `assets/capturas/`) contra el laboratorio; `--instalador` necesita Docker |

El CI (`.github/workflows/ci.yml`) corre las pruebas rápidas en Python 3.11 a 3.15 sobre Ubuntu y en 3.15 sobre Windows y macOS, y las del laboratorio en 3.11 y 3.15. Otro workflow (`docs.yml`) arma la documentación en cada PR y publica el sitio al fusionar en `main`: la página de inicio (`index.html` con sus capturas en `assets/`) en la raíz y la documentación en `/docs/`. Cómo verlo en local está en [DEPLOYMENT.md](https://github.com/JasRockr/Scavengr/blob/main/DEPLOYMENT.md). Los checks `test`, `lint`, `security` y `docs` son obligatorios para fusionar en `main`.

La estructura sigue capas:

```text
scavengr/
├── core/             # entidades, servicios (clasificación, descripciones, máscaras…) y el catálogo hacia el dominio
├── application/      # casos de uso: extract, validate, dictionary, report
├── infrastructure/   # lectura de la base con SQLAlchemy, caché, parser y formateador DBML, exportadores
├── config/           # carga de la configuración desde .env
├── utils/            # constantes, excepciones, logging, validadores y límites de lectura
├── api.py            # la fachada: import scavengr as sg
└── cli.py            # línea de comandos
```

Para contribuir, mira [docs/contributing.md](https://github.com/JasRockr/Scavengr/blob/main/docs/contributing.md).

## Roadmap

La [auditoría técnica](https://github.com/JasRockr/Scavengr/blob/main/docs/auditoria-tecnica/README.md#roadmap-por-fases) describe las fases hasta la v1.0. Publicadas: estabilizar (0.0.5) y el núcleo de librería con el catálogo propio y SQLAlchemy (0.5.0). En curso: la clasificación configurable (0.6.0). Después, las integraciones con dbt y BigQuery, y al final REST y MCP.

## Licencia y contacto

Apache-2.0 desde la 0.0.5. Ver [LICENSE](https://github.com/JasRockr/Scavengr/blob/main/LICENSE) y [NOTICE](https://github.com/JasRockr/Scavengr/blob/main/NOTICE). Las versiones publicadas hasta la 0.0.4.post1 se distribuyeron bajo la licencia MIT y la conservan.

Json Rivera ([@JasRockr](https://github.com/JasRockr)) · [jsonrivera@proton.me](mailto:jsonrivera@proton.me) · [Issues](https://github.com/JasRockr/Scavengr/issues)

Para reportar una vulnerabilidad, no abras un issue: sigue la [política de seguridad](https://github.com/JasRockr/Scavengr/blob/main/SECURITY.md), con un canal privado y los plazos de respuesta.
