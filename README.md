# Scavengr

[![CI](https://github.com/JasRockr/Scavengr/actions/workflows/ci.yml/badge.svg)](https://github.com/JasRockr/Scavengr/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/scavengr.svg)](https://pypi.org/project/scavengr/)
[![Documentación](https://img.shields.io/badge/docs-scavengr.jsonrivera.dev-F2A33A.svg)](https://scavengr.jsonrivera.dev/docs/)
![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)
[![Licencia](https://img.shields.io/github/license/JasRockr/Scavengr.svg)](LICENSE)

> _"Descubre lo que tus bases esconden."_

Scavengr es una herramienta de línea de comandos que lee los metadatos de una base de datos (PostgreSQL, MySQL/MariaDB o SQL Server) y genera un archivo DBML, un diccionario de datos con la sensibilidad de cada columna y un informe de calidad del esquema.

Sitio: [scavengr.jsonrivera.dev](https://scavengr.jsonrivera.dev/) · Documentación completa, con la referencia de la API: [scavengr.jsonrivera.dev/docs](https://scavengr.jsonrivera.dev/docs/).

### Así se ve

`scavengr extract` contra el PostgreSQL del laboratorio, con un usuario de solo lectura, en una terminal:

![Salida de scavengr extract: sesión de solo lectura, un aviso con los objetos que esta versión no extrae y el resumen con 7 tablas, 33 columnas, 4 relaciones y 2 índices](https://scavengr.jsonrivera.dev/assets/capturas/extract.svg)

Con un usuario que puede escribir en SQL Server, que no tiene modo de solo lectura, la salida termina con un aviso de seguridad:

![Salida de scavengr extract contra SQL Server con el usuario sa: termina con un aviso de seguridad porque el usuario puede escribir en la base](https://scavengr.jsonrivera.dev/assets/capturas/seguridad.svg)

Son salidas reales de la CLI, que `scripts/capturas_pagina.py` regenera contra el laboratorio. Al redirigir la salida (o con `NO_COLOR`), la CLI escribe lo mismo en texto plano, una línea por mensaje.

## Estado del proyecto

Scavengr está en alfa. En octubre de 2026 hice una [auditoría técnica](docs/auditoria-tecnica/README.md) con un laboratorio de bases reales y encontré fallos que dan resultados incorrectos sin avisar. Los estoy corrigiendo en la versión 0.0.5. Hasta entonces, ten en cuenta estas limitaciones:

- **Clasificación de sensibilidad:** se basa solo en el nombre de la columna y en un catálogo fijo en el código: un nombre que no está en el catálogo queda en BAJO. Las reglas configurables y el muestreo opcional de valores llegan en la Fase 1 (C5). Las citas legales de cada categoría y sus fuentes están en [Fuentes legales](https://scavengr.jsonrivera.dev/docs/legal/fuentes/).

## Instalación

Necesitas Python 3.11 o superior.

```bash
pip install scavengr                 # sin drivers de base de datos
pip install "scavengr[postgres]"     # PostgreSQL (psycopg2-binary)
pip install "scavengr[mysql]"        # MySQL/MariaDB (mysql-connector-python)
pip install "scavengr[mssql]"        # SQL Server (pyodbc)
pip install "scavengr[all-db]"       # los tres
```

La versión publicada en PyPI (0.0.4.post1) todavía declara Python 3.8+. La rama `main` ya exige 3.11, porque la 3.10 dejó de recibir parches de seguridad el 1 de octubre de 2026.

Para SQL Server también necesitas un [driver ODBC de Microsoft](https://learn.microsoft.com/es-es/sql/connect/odbc/download-odbc-driver-for-sql-server) instalado en el sistema.

## Configuración

Scavengr lee la conexión de variables de entorno o de archivos `.env`. Para crear uno con la plantilla:

```bash
scavengr init            # crea .env en el directorio actual
scavengr init --global   # crea ~/.scavengr.env
```

También puedes copiar [`.env.example`](.env.example).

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
| `SOURCE_SYSTEM_NAME` | No | Nombre del sistema que aparece en el diccionario |
| `SOURCE_SYSTEM_VERSION` | No | Versión del sistema |
| `SOURCE_ENVIRONMENT` | No | Entorno (`production` por defecto) |
| `OUTPUT_FILE_PREFIX` | No | Prefijo del archivo que genera `extract` sin `-o` (`diccionario_datos` por defecto) |

Con `--env-file` se lee solo ese archivo; las variables del proceso completan lo que no defina. Sin `--env-file`, cada variable sale del primer nivel que la tenga: variables del proceso, `.env.local`, `.env` (los dos del directorio actual) y `~/.scavengr.env`. `extract` muestra qué archivos cargó.

## Uso

```bash
scavengr extract -o esquema.dbml                     # lee la base y genera el DBML
scavengr validate -i esquema.dbml                    # revisa el DBML
scavengr dictionary -i esquema.dbml -o dicc.xlsx     # diccionario de datos
scavengr report -i esquema.dbml -o informe.xlsx      # informe de calidad
scavengr info                                        # versión, drivers y entorno
```

Cada comando dice qué hizo y termina con código 0 si salió bien o 1 si no. Los avisos y errores van a la salida de errores. En una terminal, los resúmenes salen en tablas y los avisos en paneles; al redirigir la salida (o con `NO_COLOR`), es texto plano, una línea por mensaje, como en este ejemplo:

```text
$ scavengr extract -o esquema.dbml
Configuración cargada desde: .env
Base de datos: postgresql en localhost:5432
Sesión de solo lectura: Scavengr no puede modificar la base.
Aviso: La base tiene objetos que esta versión no extrae: 1 tabla particionada, 1 vista, 2 comentarios. Van listados al inicio del DBML.
DBML generado: esquema.dbml (7 tablas, 33 columnas, 4 relaciones, 1,963 bytes)

$ scavengr validate -i esquema.dbml
Aviso: Tabla 'public.eventos_2026' no tiene primary key definida
Aviso: Tabla 'ventas.items_hist' no tiene primary key definida
DBML válido: esquema.dbml (7 tablas, 4 relaciones)
2 advertencias encontradas (2 tablas sin PK)
```

`scavengr <comando> --help` muestra las opciones de cada comando, y `scavengr --verbose <comando>` muestra el detalle de cada paso. Con `NO_COLOR=1` la salida va sin colores y en texto plano. Si algo no funciona como esperas, empieza por `scavengr info`: dice qué versión corre, desde qué entorno, qué dependencias y drivers faltan, y si hay otra instalación de Scavengr en el `PATH` que pueda confundirte. La guía [Primeros pasos](https://scavengr.jsonrivera.dev/docs/guide/quickstart/) muestra la salida de cada comando, cómo definir las variables en PowerShell, cmd o bash, y cómo probar todo contra el laboratorio de Docker sin una base propia.

### `extract`

Lee tablas, columnas, tipos, PK, FK e índices, y escribe un archivo DBML que se puede abrir en [dbdiagram.io](https://dbdiagram.io).

| Opción | Qué hace |
| --- | --- |
| `-o`, `--output` | Archivo de salida. Sin esta opción usa `<OUTPUT_FILE_PREFIX>_extracted.dbml` |
| `--env-file` | Archivo `.env` que quieres usar; con él no se leen los otros `.env` |
| `--cache` | Guarda los metadatos en la caché del usuario y los reutiliza durante 24 horas |
| `--force-refresh` | Con `--cache`, descarta lo guardado y vuelve a leer la base |

La caché vive en la carpeta de caché del usuario (`%LOCALAPPDATA%\Scavengr\Cache` en Windows, `~/.cache/scavengr` en Linux, `~/Library/Caches/Scavengr` en macOS; `SCAVENGR_CACHE_DIR` la cambia). Guarda en JSON solo la estructura de la base, nunca valores de las filas ni contraseñas, con una entrada por tipo, host, puerto, base y usuario. Lo vencido se borra solo; `scavengr cache info` muestra qué hay y `scavengr cache clear` lo borra.

### `validate`

Revisa el archivo con la gramática completa de DBML (con [pydbml](https://pypi.org/project/pydbml/)) y da la línea y la columna de un error de sintaxis. Después informa todos los problemas de una vez: tablas o columnas repetidas, tablas sin columnas, índices vacíos o con columnas que no existen, y relaciones hacia tablas o columnas que no existen o de una columna hacia sí misma. Coincide con el parser oficial (`@dbml/core`) en un corpus de archivos válidos e inválidos. Las tablas sin PK y los patrones de PostgreSQL (camelCase, tipos con espacios) son advertencias.

### `dictionary`

Genera una fila por columna con 19 campos: `TABLA`, `NOMBRE_DATO`, `TIPO_DE_DATO`, `LONGITUD`, `DESCRIPCION`, `REGEX`, `MASCARA`, `CRITERIOS_CALIDAD`, `TABLA_MAESTRA`, `CAMPO_MAESTRO`, `TIPO_RELACION`, `ES_MAESTRA`, `ES_PK`, `ES_NULLABLE`, `EJEMPLOS_VALIDOS`, `FUENTE_CAPTURA`, `MODULO`, `SENSIBILIDAD` y `OBSERVACIONES`.

La sensibilidad va de `BAJO` a `CRÍTICO` (`BAJO`, `MEDIO`, `ALTO`, `CRÍTICO`) y se decide por el nombre de la columna; Scavengr no lee los datos.

El formato sale de la extensión de `-o` (`.xlsx`, `.csv` o `.json`), o lo fijas con `-f excel|csv|json`. El CSV va con BOM para que Excel lea bien los acentos; el JSON, sin BOM.

### `report`

Genera un informe con el resumen del esquema, una puntuación de calidad (completitud, integridad referencial, consistencia de nombres y documentación), la distribución de tipos, las relaciones, la sensibilidad y recomendaciones.

Con `-o informe.xlsx` sale un Excel de 5 hojas: Resumen General, Calidad de Datos, Tipos de Datos, Seguridad y Recomendaciones. Con `-o informe.json` sale JSON. Con otra extensión, el comando falla sin escribir nada.

### `init`

Crea el archivo `.env` con la plantilla. Si ya existe, pregunta antes de sobrescribirlo.

### `info`

Muestra la versión de Scavengr y de Python, los drivers instalados de cada motor (o cómo instalar el que falte), qué archivos `.env` se cargarían (nunca su contenido), la carpeta de la caché y los enlaces a la documentación. Sirve para revisar el entorno o adjuntarlo a un reporte.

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
| `ruff check scavengr tests` | Errores reales de código. Bloquea en CI |
| `bandit -r scavengr -ll` | Problemas de seguridad de severidad media o alta. Bloquea en CI |
| `mypy scavengr` | Tipos. Informativo hasta la Fase 1 |
| `mkdocs build --strict` | Arma la documentación y falla ante cualquier aviso. Requiere el extra `docs` |
| `python scripts/capturas_pagina.py` | Regenera las capturas de la página de inicio (`index.html`, `assets/capturas/`) contra el laboratorio |

El CI (`.github/workflows/ci.yml`) corre las pruebas rápidas en Python 3.11 a 3.14 sobre Ubuntu y en 3.14 sobre Windows y macOS, y las del laboratorio en 3.11 y 3.14. Otro workflow (`docs.yml`) arma la documentación en cada PR y publica el sitio al fusionar en `main`: la página de inicio (`index.html` con sus capturas en `assets/`) en la raíz y la documentación en `/docs/`. Cómo verlo en local está en [DEPLOYMENT.md](DEPLOYMENT.md). Los checks `test`, `lint`, `security` y `docs` son obligatorios para fusionar en `main`.

La estructura sigue capas:

```text
scavengr/
├── core/             # entidades, interfaces y servicios (clasificación, descripciones, máscaras…)
├── application/      # casos de uso: extract, validate, dictionary, report
├── infrastructure/   # conectores y escáneres de BD, caché, parser y formateador DBML, exportadores
├── config/           # carga de la configuración desde .env
├── utils/            # constantes, excepciones, logging y validadores
└── cli.py            # línea de comandos
```

Para contribuir, mira [docs/contributing.md](docs/contributing.md).

## Roadmap

La [auditoría técnica](docs/auditoria-tecnica/README.md#roadmap-por-fases) describe las fases hasta la v1.0: primero estabilizar (0.0.5), luego un modelo de datos propio con SQLAlchemy y pydbml, después la librería y las integraciones con dbt y BigQuery, y al final REST y MCP.

## Licencia y contacto

MIT. Ver [LICENSE](LICENSE).

Json Rivera ([@JasRockr](https://github.com/JasRockr)) · [jsonrivera@proton.me](mailto:jsonrivera@proton.me) · [Issues](https://github.com/JasRockr/Scavengr/issues)
