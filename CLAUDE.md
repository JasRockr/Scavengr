# Scavengr — guía para Claude Code

Scavengr extrae metadatos de bases de datos (PostgreSQL, MySQL/MariaDB, SQL Server), clasifica la sensibilidad de las columnas (Ley 1581 de Colombia, PCI, GDPR) y genera DBML, diccionarios Excel y reportes. Objetivo v1.0: una librería Python usable como dependencia, con integraciones a dbt y BigQuery primero y REST/MCP después.

Fuente de verdad: `docs/auditoria-tecnica/README.md`. Si este archivo la contradice, gana la auditoría; avisa de la contradicción.

## Decisiones tomadas (no reabrir sin preguntar)

- Ramas `feat/*`, `fix/*` y `chore/*` desde `main`.
- Licencia: Apache-2.0 desde la 0.0.5 (las versiones hasta la 0.0.4.post1 siguen MIT).
- SQL Server: pyodbc vía SQLAlchemy por defecto; pymssql como extra opcional.
- Reflexión de esquemas: SQLAlchemy 2.x Inspector. SQL nativo solo para extras (procedimientos, triggers, estadísticas) y para el texto propio del motor que Inspector no da tal cual (tipo, valor por defecto y método de índice).
- DBML: escritor propio sobre el catálogo (pydbml escribe sin sanear lo que DBML no admite y es cuadrático: más de 10 min con 100 000 columnas, spike del PR 1d); pydbml para leer; `@dbml/core` como validador en CI.
- Modelo canónico: Pydantic v2, contrato versionado `scavengr.catalog/v2` (desde la 0.6; Scavengr sigue leyendo `v1`). El DBML deja de ser formato intermedio.
- Python `>=3.11`: solo versiones con soporte de seguridad (la 3.10 dejó de tenerlo el 1 oct 2026; esto reemplaza el `>=3.10` de la auditoría). Dependencias con rangos (`>=x,<y`), nunca pines exactos.
- PostgreSQL: `psycopg2-binary` durante la Fase 1; psycopg 3 se evalúa aparte.
- Compatibilidad antes de la 1.0 (alfa): la API de Python puede romperse en cualquier versión menor, con entrada en el CHANGELOG y una línea de cómo migrar; un `DeprecationWarning` solo cuando sale barato. La CLI (comandos y flags), las variables del `.env` y el contrato del catálogo avisan antes de cambiar. `scavengr.catalog/v2` es extensible: acepta y conserva las claves que no conoce, así que crece con campos opcionales sin cambiar de versión; un cambio incompatible exige `v3`. Desde la 1.0, o desde que haya usuarios probando en entornos reales, todo cambio incompatible avisa con `DeprecationWarning` durante dos versiones menores. Esto reemplaza las "dos versiones menores" de la auditoría para la etapa alfa y el "se retira en la 0.7" decidido en la Fase 1.
- Reglas configurables, muestreo de valores (resto de C5), M5 y el llenado de `stats` son de la Fase 2. Los nombres de primer nivel de la 0.0.5 (`scavengr.DBMLParser`…) se quitan en la 0.6.

## Fase actual: 2 — Clasificación (v0.6.0)

Trabaja solo en tareas de esta fase salvo que se pida otra cosa. La Fase 1 se publicó como 0.5.0 el 27 dic 2026. Alcance: reglas de clasificación en YAML (paquetes `co-ley1581`, `pci` y `gdpr`, y reglas propias del usuario), tokenizador nuevo, confianza y explicación de cada clasificación, muestreo opcional de valores (Luhn, cédula, NIT con dígito de verificación), M5 (el clasificador de módulos mira el esquema) y las estadísticas de tabla reservadas en `stats` del catálogo (filas y espacio). Puerta de salida:

- Calidad medida en CI: recall ≥ 90 % sobre un benchmark etiquetado y ampliado, y precisión ≥ 85 % en ALTO y CRÍTICO.
- `confidence` y la explicación de cada clasificación visibles en todas las salidas.
- Muestreo apagado por defecto. Con él: solo conteos y patrones (ningún valor en logs, caché, catálogo ni salidas), límite de filas y `statement_timeout`; el permiso que exige (SELECT sobre las tablas) se avisa.
- Reglas del usuario seguras: YAML con `safe_load`, límite de tamaño y expresiones regulares sin riesgo de ReDoS.
- Cada etiqueta legal cita el artículo correcto; `co-ley1581` se presenta como sugerencia (la revisión legal es de la Fase 4).
- Sin regresión de la Fase 1: la demo, el consumidor tipado y el laboratorio siguen en verde; `scavengr.catalog/v2` es extensible (crece con campos opcionales sin cambiar de versión) y Scavengr sigue leyendo `v1`.
- CI en verde con Python 3.11–3.15.
- `gate-reviewer`: "Puerta superada".

## Comandos

```bash
pip install -e ".[dev,postgres,mysql,mssql]"
pytest tests -m "not lab" -q              # rápido, con mocks
docker compose -f tests/lab/docker-compose.yml up -d --wait
npm ci --prefix tests/lab                  # una vez
pytest tests/integration -m lab -q         # contra el laboratorio
node tests/lab/dbmlcheck.js <archivo.dbml> # parser oficial de DBML
ruff check scavengr tests scripts examples # bloquea en CI (E, F, W, B, UP, I; 88 columnas)
ruff format --check scavengr tests scripts examples # bloquea en CI (formato)
bandit -r scavengr -ll                     # bloquea en CI (severidad media o alta)
mypy scavengr                              # bloquea en CI (modo estricto)
mkdocs build --strict                      # documentación (extra docs); bloquea en el job docs
```

Comandos y rutas deben funcionar en Windows (PowerShell) y en Linux.

## Reglas de código (invariantes)

- Toda tabla se identifica por `(schema, table)`. Nunca asociar índices, PK o FK solo por nombre de tabla.
- FK compuestas conservan el orden de columnas; nunca producto cartesiano.
- Visibilidad incompleta (constraints ocultas, permisos) = advertencia explícita en el resultado. Nunca un éxito silencioso con datos incompletos.
- Librería sin `print()`, sin `sys.exit()` y sin configurar logging global (logger por módulo + `NullHandler`). La salida a consola vive solo en `cli.py`.
- Excepciones tipadas que heredan de `ScavengrError`; nada de `raise Exception(...)`.
- Conexiones de solo lectura (`SET TRANSACTION READ ONLY` o equivalente); contraseñas nunca en logs ni en caché.
- URL de SQLAlchemy armadas por partes (`URL.create`), nunca con `odbc_connect` que lleve la contraseña: `str(url)` la mostraría. Ninguna URL ni `Engine` se registra sin `hide_password`.
- En una FK de Inspector, `referred_schema=None` es el esquema por defecto de la conexión (`default_schema_name`), nunca el esquema de la tabla de origen.
- El catálogo no guarda host, puerto ni usuario: solo motor, versión del servidor, nombre de la base y fecha.
- Los valores de las columnas (muestreo) nunca se persisten ni se registran; solo conteos y patrones.
- Salidas controladas: ningún error silencioso ni traceback al usuario; lo que no se pudo procesar se avisa en el resultado y, si aplica, comentado en el archivo.
- Seguridad de quien usa la herramienta y de sus datos: sin vulnerabilidades explotables (inyección, rutas, permisos, secretos en logs o caché); los instaladores que se ejecutan con `| sh` o `| iex` muestran un plan antes de cambiar nada y nunca piden administrador.
- Las etiquetas legales citan el artículo correcto. La Ley 1581 no define "privado/semiprivado/público"; no atribuirlo al Art. 6.

## Cómo trabajar

- Cada fix de un hallazgo (C, A y M de la auditoría; N y F encontrados después) lleva primero un test que falla y luego el arreglo; contra el laboratorio cuando toca la base. Conventional Commits pequeños con el ID: `fix(scanner): ... [C2]`.
- Documentación en sincronía con lo implementado en el mismo PR: README (es también la página de PyPI), `docs/`, `index.html`, `.env.example` (la plantilla de `init`) y CHANGELOG, con ejemplos de ejecuciones reales. La vía de instalación principal es el instalador propio (`install/`); las alternativas, PyPI (pip, pipx, uv) y el repositorio.
- No cambies comandos ni flags de la CLI sin preguntar. Las rutas de import y la API de Python siguen la regla de compatibilidad de las decisiones tomadas.
- No publiques en PyPI, no hagas push a `main` ni cambies la licencia sin confirmación explícita.
- Tras cambiar conectores, scanners, extract, parser o formatter, corre la skill `lab-check`. Antes de cerrar una fase, el subagente `gate-reviewer`.
