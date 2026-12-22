# Changelog

Los cambios notables de cada versión. El formato sigue [Keep a Changelog](https://keepachangelog.com/es/1.1.0/) y el proyecto usa [Semantic Versioning](https://semver.org/lang/es/). Las fechas son las de publicación en PyPI.

## [Unreleased]

### Added

- Catálogo `scavengr.catalog/v1` (`scavengr.catalog`): los metadatos en JSON con un contrato versionado, para otros programas. Cada tabla, identificada por esquema y nombre, lleva sus columnas, llave primaria, llaves foráneas, restricciones UNIQUE e índices, con las columnas en el orden de cada restricción; los avisos (`warnings`) y los objetos no extraídos (`unextracted`) llevan códigos estables y los objetos afectados. Nunca lleva host, puerto, usuario, contraseña ni valores de las filas. `extract` lo deja en `ExtractionResult.catalog`; `parse_catalog` lo lee y lanza `InvalidCatalog` si no cumple el contrato. El JSON Schema se publica en https://scavengr.jsonrivera.dev/schemas/catalog/v1.json. Dependencia nueva: `pydantic>=2.10,<3`.
- Los escáneres dan sus avisos de visibilidad con código y objetos (`get_visibility_issues`); `get_visibility_warnings` sigue devolviendo los mensajes.
- Fuente con SQLAlchemy Inspector (`scavengr.infrastructure.source`: `create_engine_from_config` y `scan`), que arma el catálogo directo desde la base. La estructura (tablas, vistas, columnas, PK, FK, UNIQUE e índices) sale de Inspector y el tipo, el valor por defecto y el método de cada índice, del texto propio del motor. Suma lo que la ruta actual lista como no extraído: comentarios de tablas y columnas, vistas, tablas particionadas con sus particiones, nombres de PK, restricciones UNIQUE (también en SQL Server) y la versión del servidor. La URL se arma por partes, sin la contraseña a la vista, y la sesión se abre en solo lectura en PostgreSQL y MySQL/MariaDB. En el laboratorio da el mismo catálogo que `extract` en los tres motores, con usuario de solo lectura y administrador, salvo esas mejoras. `extract` todavía no la usa: el cambio llega en su propio PR.

### Changed

- Dependencia nueva: `sqlalchemy>=2.0,<3` (el wheel pesa unos 2,4 MB; su única dependencia, `typing_extensions`, ya llegaba con pydantic).
- La caché de metadatos pasa al formato 7 (avisos con código y fecha de extracción): las entradas anteriores no se usan y se vuelven a leer de la base.
- Python 3.15 en el CI (pruebas rápidas en 3.11–3.15 sobre Ubuntu y 3.15 sobre Windows y macOS; laboratorio en 3.11 y 3.15) y en los clasificadores del paquete.
- ruff bloquea con pycodestyle, pyflakes, bugbear, pyupgrade y el orden de los imports, con líneas de 88 columnas, y mypy en modo estricto pasa de informativo a bloqueante, acotado a la 2.5 (`mypy>=2.5,<2.6`, como ruff): una versión menor nueva puede sumar errores y llega en su propio PR de Dependabot. Las anotaciones usan la sintaxis moderna (`list[str]`, `X | None`); el cambio mecánico está en `.git-blame-ignore-revs`. Una prueba fija que la librería no imprime, no termina el proceso ni configura el logging global fuera de la CLI.
- La página de inicio muestra el instalador propio en lugar de `pip install`: el comando para Linux y macOS y el de Windows van en un bloque centrado bajo la portada, cada uno con un botón para copiarlo ("Copiar" al pasar el mouse, "Copiado" al hacer clic, anunciado a lectores de pantalla), y un enlace a las otras formas de instalar. Sin JavaScript los botones no aparecen; si el portapapeles falla, la página lo dice y deja el comando seleccionado. La captura del instalador se toma contra PyPI, sin `--from`: muestra la versión publicada que obtiene quien lo ejecuta. La bienvenida capturada lleva la versión del último corte del CHANGELOG; con la de setuptools-scm, después de publicar la 0.0.5 decía 0.0.6.

### Fixed

- README, la documentación y la página de inicio decían que las reglas configurables y el muestreo de valores llegaban en la Fase 1. Según la auditoría son de la Fase 2 (Clasificación); la Fase 1 es el núcleo de librería.

## [0.0.5] - 2026-12-20

Esta versión (0.0.5) es la Fase 0 de la [auditoría técnica](https://github.com/JasRockr/Scavengr/blob/main/docs/auditoria-tecnica/README.md): estabilizar antes de agregar funciones.

### Added

- `SECURITY.md`: versiones con soporte, cómo reportar una vulnerabilidad en privado (el formulario de GitHub o correo), plazos de respuesta, divulgación coordinada a 90 días y alcance.
- Laboratorio de bases de datos en `tests/lab`: PostgreSQL 16, MariaDB 10.11 y SQL Server 2022 con Docker Compose, en puertos no estándar (5433, 3307 y 14333) y con un rol `lector` de solo lectura. Incluye `@dbml/core` para validar el DBML con el parser oficial. El rol `lector` tiene `SELECT` sobre las tablas de los tres esquemas, como dice la auditoría (N3), y `tests/lab/package.json` instala `@dbml/core` junto a `dbmlcheck.js` (N5).
- Pruebas de integración contra el laboratorio (`pytest -m lab`). Lo que es de M2 (los comentarios), fuera de la Fase 0, queda como `xfail` estricto: la prueba avisa en cuanto empiece a pasar (N4).
- CI en GitHub Actions (`ci.yml`): `lint` (ruff), `security` (bandit y pip-audit), pruebas en Python 3.11–3.14 sobre Ubuntu y en 3.14 sobre Windows y macOS, y pruebas del laboratorio en 3.11 y 3.14 (M4).
- Dependabot semanal para pip, GitHub Actions y npm del laboratorio.
- La auditoría técnica, en `docs/auditoria-tecnica/`.
- Workflow `docs.yml`: arma la documentación con `mkdocs build --strict` en cada PR y publica el sitio en GitHub Pages al fusionar en `main` (la página de inicio en `/` y MkDocs en `/docs/`).
- Extra `docs` con las dependencias de la documentación: `pip install -e ".[docs]"`.
- `DB_ENCRYPT` y `DB_TRUST_SERVER_CERTIFICATE`, opcionales, para el cifrado de la conexión a SQL Server. Sin definirlas, decide el driver ODBC (A6).
- `ExtractionResult.from_cache` indica si los metadatos salieron de la caché; `extract` lo muestra en el resumen.
- `scavengr.cli.main` acepta la lista de argumentos (`main(["validate", "-i", "x.dbml"])`), útil para probar la CLI sin un proceso aparte.
- `Relationship` trae `columns`, `ref_columns` y `constraint_name`: una FK compuesta es una sola relación con sus columnas en orden. `from_column` y `to_column` siguen existiendo y son la primera columna de cada lado.
- Prueba que mantiene alineada la documentación: falla si el README, `docs/guide/` o la página de inicio anuncian como limitación un hallazgo que el CHANGELOG ya da por corregido. Plantilla de PR con la lista de documentación a revisar.
- `ExtractionResult.warnings`: lo que la extracción no pudo ver (ninguna tabla visible, ninguna PK visible, avisos del motor). `extract` muestra cada uno como `Aviso:` antes del resumen. Los escáneres exponen `get_visibility_warnings()`; el de SQL Server avisa de los valores por defecto ocultos por falta de `VIEW DEFINITION`.
- `ExtractionResult.security_warnings` y `ExtractionResult.read_only_session`: los riesgos de seguridad de la conexión van aparte de los avisos de visibilidad, y el resultado dice si la sesión quedó en solo lectura. `extract` confirma la sesión de solo lectura con una línea y muestra los avisos de seguridad en un recuadro al final. Los conectores exponen `read_only` y `session_warnings`, y los escáneres `get_security_warnings()`.
- Comando `scavengr cache`: `info` muestra dónde está la caché, cuánto ocupa y cada entrada (base, usuario, antigüedad, si sigue vigente); `clear` la borra con confirmación (`--yes` la omite) y `clear --expired` borra solo lo vencido. También muestran y borran la caché `.scavengr_cache/` que versiones anteriores dejaban en el directorio de trabajo. En la librería, `MetadataCache` gana `list_entries()`, `prune()` y `clear(expired_only=True)`, y `default_cache_dir()` da la carpeta.
- `DictionaryResult.warnings`: campos del diccionario que no se pudieron calcular, agrupados por campo y error, con las columnas afectadas. `dictionary` los muestra como `Aviso:`.
- `Index.schema` (opcional) y `Index.full_table`: el índice sabe de qué esquema es su tabla.
- La documentación (MkDocs) usa la identidad de la página de inicio (ámbar en el tema oscuro, grafito en el claro) y deja de cargar Google Fonts: usa las fuentes del sistema, como la página. El logo y la pestaña "Sitio" llevan a la página de inicio. La portada de la documentación tenía un aviso de alfa con fallos ya corregidos; ahora dice el estado real. Los metadatos del paquete suman clasificadores (`Environment :: Console`, `Natural Language :: Spanish`, `Topic :: Security`, `Intended Audience :: Information Technology`).
- El README muestra las capturas reales de la CLI (las mismas de la página de inicio) y enlaza el sitio. En los metadatos del paquete, `Homepage` apunta al sitio y se añade `Changelog`.
- Página de inicio nueva, con la identidad de la CLI (terminal oscura y acento ámbar, tema claro opcional). Muestra capturas reales de `extract` contra el laboratorio, la del aviso de seguridad de SQL Server y filas reales del diccionario, que regenera `scripts/capturas_pagina.py`. No carga fuentes, scripts ni imágenes de terceros, para no pasarle a otros la IP de quien la visita; funciona sin JavaScript (salvo el cambio de tema) y en móvil.
- Comando `scavengr info`: versión de Scavengr y de Python, sistema, drivers instalados de cada motor (o cómo instalar el que falte, y en SQL Server los drivers ODBC disponibles), qué archivos `.env` se cargarían (nunca su contenido), carpeta de la caché y enlaces a la documentación, las fuentes legales y el repositorio. En una terminal interactiva, con el nombre en ASCII art. Además avisa, sin tocar nada, de otras instalaciones de Scavengr en el `PATH` (con su versión, si son editables y el comando para quitarlas), de si el comando `scavengr` ejecuta otra instalación y de la caché de versiones anteriores. Si falta una dependencia obligatoria, la CLI usa la salida en texto plano en lugar de terminar en un traceback, e `info` dice cuáles faltan.
- CLI más visual en una terminal interactiva, con [rich](https://pypi.org/project/rich/) y [rich-argparse](https://pypi.org/project/rich-argparse/) (`rich>=13.7,<16`, `rich-argparse>=1.5,<2`): resúmenes en tablas, avisos y errores en paneles, el aviso de seguridad en un panel rojo, el paso en curso durante `extract`, las líneas del DBML alrededor de un error de sintaxis en `validate` y la ayuda con color, con el acento ámbar de la página de inicio. Sin terminal (archivo, pipe, CI o `NO_COLOR`), la salida no cambia. En la librería, `ExtractMetadata` acepta `progress` (se llama con el paso en curso; la librería sigue sin escribir en la consola) y `DictionaryResult` trae `sensitivity_counts`.
- Página [Fuentes legales](https://scavengr.jsonrivera.dev/docs/legal/fuentes/) (`docs/legal/fuentes.md`): cada norma que cita el clasificador, con el texto literal consultado, la URL, la fecha y la huella SHA-256 del documento descargado. En la librería, `DOCUMENTOS_LEGALES` y `FUENTES_LEGALES` en `scavengr.core.services`, y `analyze_sensitivity` devuelve `termino` (el término que coincidió) y `fuentes` (las claves de sus citas).
- Los escáneres exponen `get_unextracted_objects()`: lo que la base tiene y esta versión no extrae. `DBMLFormatter.gaps` lista lo que no se pudo escribir tal cual. `ReportResult.warnings`, como `DictionaryResult.warnings`. El resultado de `DBMLParser.parse()` trae `warnings`.
- Dependencia `pydbml>=1.2,<2`, con `pyparsing>=3.0,<4` acotado porque pydbml 1.2 usa nombres de pyparsing que la 4 anuncia que va a retirar. `ValidationIssue.column`: la columna de un error de sintaxis.
- Corpus de `validate` en `tests/fixtures/dbml/`: DBML válidos e inválidos, entre ellos los que generaba la 0.0.4 contra el laboratorio. Una prueba exige que `validate` coincida con `@dbml/core` en todos.
- `Index.expressions`: por cada elemento de `columns`, si es una expresión (`lower(email)`) y no una columna. El parser de DBML lo llena al leer un índice con expresiones.
- Instalador para Windows (`install.ps1`) y para Linux y macOS (`install.sh`), publicados en el sitio con su huella SHA-256 (`SHA256SUMS`): `irm https://scavengr.jsonrivera.dev/install.ps1 | iex` o `curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh`. Revisan el equipo (Python 3.11+, uv, pipx, instalaciones anteriores), preguntan qué motores usarás, muestran un plan y solo después instalan Scavengr aislado con uv o pipx; al final revisan el driver ODBC si elegiste SQL Server y muestran `scavengr info`. Sin permisos de administrador ni telemetría. Opciones para CI y scripts: `--yes`, `--engines`, `--dry-run`, `--from`, `--python`, `--remove-previous` y `--no-modify-path` (`-Yes`, `-Engines`… en Windows). Con `--uninstall` (`-Uninstall`) desinstalan, con plan y confirmación: quitan Scavengr con su gestor, las entradas de la caché (solo las de Scavengr) y la configuración, y nunca tocan los `.env`, los archivos generados ni la carpeta compartida del `PATH`. Solo instalan la 0.0.5 o una posterior: con una anterior en PyPI se detienen sin cambiar nada. `install.ps1` es para Windows: con `pwsh` en Linux o macOS se detiene y remite a `install.sh`. El job `installer` del CI los revisa con ShellCheck y PSScriptAnalyzer y los ejecuta en Linux, macOS y Windows (PowerShell 5.1 y 7), con pipx y con uv.
- Bienvenida en el primer uso: la primera vez que se usa la CLI en una terminal, antes del comando, sale el nombre con los pasos para empezar, qué lee Scavengr de la base y qué drivers hay. Sale una vez (lo recuerda la marca `welcome` en la carpeta de configuración del usuario, que guarda solo la versión y la fecha), nunca sin terminal y nunca con `SCAVENGR_NO_WELCOME=1`. `SCAVENGR_CONFIG_DIR` cambia la carpeta.
- Capturas de la bienvenida y del instalador en el README y en la guía de instalación, generadas por `scripts/capturas_pagina.py` (`--instalador`, con Docker) y cubiertas por la prueba que exige que estén al día.
- La referencia de la API documenta `EnvConfigManager`, la caché de metadatos (`MetadataCache`, `default_cache_dir`) y `setup_logging`. Una prueba ejecuta los ejemplos de los docstrings: los que necesitan una base, archivos o la consola están marcados como ilustrativos.
- Publicación en PyPI desde GitHub Actions (`.github/workflows/publish.yml`) con Trusted Publishing: sin tokens, al publicar una GitHub Release, con un solo build revisado por `twine check --strict`, el tag comprobado contra la versión construida, la aprobación del autor en el entorno `pypi` y atestaciones del build. El procedimiento está en `DEPLOYMENT.md`.

### Changed

- **Licencia: Apache-2.0** desde esta versión (`LICENSE` con el texto oficial y `NOTICE` con el aviso de copyright, declarados en el paquete como expresión SPDX). Las versiones publicadas hasta la 0.0.4.post1 se distribuyeron bajo MIT y la conservan.
- ruff es el único linter y formateador: `ruff format` y el orden de los imports bloquean en CI y corren en `pre-commit` con la misma versión (`ruff>=0.17,<0.18`). black, isort y flake8 salen de las dependencias de desarrollo y de `pre-commit`, donde aplicaban reglas que el CI no exigía. El código se reformateó una vez; ese commit está en `.git-blame-ignore-revs`.
- Python mínimo: 3.11. La 3.10 dejó de recibir parches de seguridad el 1 de octubre de 2026 (M4).
- Las dependencias pasan de versiones exactas a rangos (`>=x,<y`). Mínimos que suben por seguridad: `python-dotenv>=1.2.2` (PYSEC-2026-2270) y, en el build, `setuptools>=78.1.1` (CVE-2025-47273).
- `safety` sale de las dependencias de desarrollo; la auditoría de dependencias la hace `pip-audit`.
- README y `docs/` reescritos para describir lo que el código hace hoy, con las limitaciones conocidas.
- La documentación se publica desde GitHub Actions; `/docs/` mostraba el Markdown sin procesar porque Pages lo servía con Jekyll. `DEPLOYMENT.md` describe el flujo real.
- La página del CHANGELOG en la documentación muestra el CHANGELOG completo, no solo un enlace.
- Los conectores lanzan `ConnectionFailed` cuando no pueden conectar y `ProcessingError` cuando falla una consulta, en lugar de `Exception`; el error del driver queda en `__cause__`. `ConfigError` hereda ahora de `ScavengrError`, y las dos se importan también desde `scavengr.utils`. Quien capturaba `Exception` no nota el cambio (M1).
- **Cambio de comportamiento:** con `--env-file` solo se lee ese archivo; las variables del proceso completan lo que no defina. Sin `--env-file`, la precedencia es variables del proceso > `.env.local` > `.env` > `~/.scavengr.env`, combinada variable por variable. Antes `~/.scavengr.env` pisaba al `--env-file` y a las variables del proceso (A1).
- `EnvConfigManager` lee los `.env` sin escribir en `os.environ` y expone `loaded_files`; `extract` muestra qué archivos cargó. Un `--env-file` que no existe y un `DB_PORT` no numérico dan `ConfigError`; antes se buscaba otro archivo o se usaba el puerto por defecto en silencio. Los `.env` en UTF-16, como los que escribe `echo … > .env` en Windows PowerShell 5.1, se leen; uno en otra codificación da `ConfigError` en lugar de `UnicodeDecodeError` (A1).
- El DBML pone entre comillas los nombres de tabla que lo necesitan (espacios, otros caracteres o palabras reservadas: `dbo."Order Details"`), también en las referencias. Antes salían sin comillas y el DBML quedaba inválido.
- **Etiquetas legales del clasificador.** Decían "Datos Privados (Art.6 Ley 1581)" y "Datos Semiprivados (Art.6 Ley 1581)", pero la Ley 1581 no define dato privado ni semiprivado (esa clasificación es de la Ley 1266 de 2008) y su art. 6 trata del tratamiento de los datos sensibles. Citaban además la LOPD española, derogada en 2018, y plazos de retención ("10 años", "7 años") sin fuente. Ahora cada categoría cita solo lo verificado en el texto oficial: dato sensible (Ley 1581, art. 5), dato personal (art. 3, lit. c), dato público (Decreto 1377 de 2013, art. 3, num. 2), RGPD, LOPDGDD y, para las tarjetas, PCI DSS v4.0.1 (requisitos 3.3.1.2, 3.4.1 y 3.5.1). La retención remite al principio de finalidad (Ley 1581, art. 4, lit. b). Las contraseñas son "Credencial de acceso", no un dato privado. El estado civil y la profesión pasan a dato público (MEDIO), como dice el Decreto 1377.
- La ayuda de la CLI está toda en español (`Uso:`, `opciones:`, `Muestra esta ayuda y sale.`); antes mezclaba los textos en inglés de argparse. La ayuda de `validate` describía la validación anterior a A4 ("No es una validación completa del formato DBML"); ahora describe la actual.
- Nada se descarta en silencio: lo que la base tiene y DBML no puede representar va en el DBML como comentario o nota, y `extract` lo avisa. La caché cambia de formato (los objetos no extraídos se guardan para avisarlos también desde la caché).
- `validate` da como errores, no como advertencias, las tablas sin columnas y los índices sin columnas, porque el parser oficial de DBML los rechaza. Sale el aviso "[MSSQL] Autoreference … será filtrada automáticamente": prometía un filtrado que nada hacía, y saltaba con jerarquías válidas (`jefe_id → id`).
- Los escáneres devuelven los índices con la misma forma en los tres motores: `(schema, table, index, type, is_unique, columns, is_expression)`. En el DBML, un índice lleva `type: btree` o `type: hash` cuando el motor lo informa; los demás tipos (`clustered`, `gin`…) no existen en DBML y no se escriben.
- `validate` avisa de cualquier índice sin columnas, porque DBML no los admite. Antes solo lo hacía en tablas que creía de MySQL y decía que las columnas se inferirían al generar el DBML: el formatter las adivinaba por el nombre del índice, un parche para el fallo de A3 que ya no hace falta.
- La caché cambia de formato por la nueva forma de los índices: las entradas guardadas con la versión anterior se ignoran y la base se vuelve a leer.
- Salida de la CLI: cada mensaje sale una vez, sin fecha ni módulo; con `--verbose` se ve el detalle de cada paso con fecha, nivel y módulo. Los resultados van a stdout y los avisos y errores a stderr. Los colores respetan `NO_COLOR`, `FORCE_COLOR` y `SCAVENGR_FORCE_COLOR`, se apagan al redirigir la salida y en Windows se activan en la consola clásica. La ayuda ya no lleva emojis.
- La librería no imprime ni configura el logging global: el paquete registra un `NullHandler`, los mensajes ya no llevan prefijos como `[INFO]` o `[ERROR]`, y lo que ya viaja en el resultado de un caso de uso (`error_message`, `issues`) se registra en DEBUG para no repetirse. `setup_logging` configura solo el logger `scavengr` (antes el raíz), escribe en stderr y no reemplaza `sys.stdout` (M1).
- **Cambio de comportamiento:** `dictionary -o x.xls` ya no se acepta: el archivo que se genera es `.xlsx`, y con extensión `.xls` Excel avisa que el formato no coincide. Usa `.xlsx` (N13).
- `get_foreign_keys()` de los tres escáneres devuelve una fila por columna de cada FK con la misma forma en todos los motores: `(constraint, schema, table, column, ref_schema, ref_table, ref_column, position)`. Antes eran 5 campos sin esquema (7 y en otro orden en SQL Server).
- En el DBML, las FK de una columna siguen dentro de la columna (`[ref: > ...]`) y las compuestas van como `Ref: s.t.(a, b) > s.u.(a, b)`, en lugar de una `ref:` por columna.
- La caché guarda la versión del formato de los metadatos; las entradas creadas por versiones anteriores se ignoran y se vuelve a leer la base.
- `get_primary_keys()` de los tres escáneres devuelve `(schema, table, column, position)` en todos los motores. Antes eran 3 campos en PostgreSQL y SQL Server y 2, sin esquema, en MySQL.
- `get_schema_info()` agrupa por `(schema, table)`: dos tablas con el mismo nombre en esquemas distintos ya no se mezclan. Cada FK es una entrada por restricción, con `columns` y `references_columns` en orden (antes, una por columna con `column` y `references_column`) (N14).
- La versión del formato de la caché pasa a 3; las entradas anteriores se ignoran.
- `scavengr init` escribe la misma plantilla que `.env.example` (antes eran dos textos y el de `init` no traía `DB_DRIVER` ni el cifrado de SQL Server). La plantilla explica cada variable, deja comentadas las opcionales con su valor por defecto y lista aparte, comentadas y con ejemplos, las variables de la consola (`SCAVENGR_CACHE_DIR`, `SCAVENGR_NO_WELCOME`, `NO_COLOR`…), que van en el perfil y no en un `.env`.
- En una instalación con pipx o uv, `scavengr info` da la orden de ese gestor para agregar el driver que falta, repitiendo los extras ya instalados (`pipx install --force "scavengr[postgres,mysql]"`); `pip install` lo habría instalado en otro Python.
- `scavengr info` daba un driver como `no instalado` cuando el paquete estaba pero no cargaba (pyodbc en un Linux sin unixODBC) y sugería reinstalarlo, que no lo arregla. Ahora dice `instalado, pero no carga`, con el motivo en una sola línea (en macOS el error trae varias) y, en SQL Server, qué instalar.
- Las capturas SVG llevan el fondo de la terminal: en el README, sobre el tema claro de GitHub o PyPI, el texto claro no se leía. Los enlaces del README son URL completas, porque el README es también la página del paquete en PyPI.
- **Cambio de comportamiento:** la caché de `extract --cache` vive en la carpeta de caché del usuario (`%LOCALAPPDATA%\Scavengr\Cache`, `~/.cache/scavengr` o `~/Library/Caches/Scavengr`; `SCAVENGR_CACHE_DIR` la cambia) y no en `.scavengr_cache/` del directorio de trabajo. Se guarda en JSON, las entradas vencidas se borran solas al guardar otra y, en Linux y macOS, la carpeta y los archivos solo son legibles por el usuario. La versión del formato pasa a 4, así que las entradas anteriores se ignoran.
- `init` tutea, como el resto de la CLI, y nombra las variables que hay que completar: `Edita el archivo .env…`, `Completa la conexión: DB_TYPE, DB_HOST, DB_NAME, DB_USER y DB_PASSWORD`, `Ejecuta: scavengr extract -o esquema.dbml`.
- El diagrama de arquitectura de la portada de la documentación es texto: en Mermaid, Material lo descargaba desde `unpkg.com` y le pasaba la IP de quien visita a un tercero. Mermaid sigue configurado como respaldo. La portada dice que la documentación consulta la API pública de GitHub para mostrar la versión y las estrellas del repositorio, la única petición a un tercero del sitio.

### Deprecated

- Las claves `DB_PORT` y `DB_DRIVER` en el diccionario de configuración que recibe el conector. La configuración normalizada usa `port` y `driver`; las claves viejas siguen funcionando con un `DeprecationWarning`. Las variables de entorno `DB_PORT` y `DB_DRIVER` no cambian.
- `scavengr.utils.provide_user_feedback`: la librería no escribe en la consola. Sigue funcionando con un `DeprecationWarning`.
- `MetadataCache(serialization="pickle")`: cargar un pickle puede ejecutar código. Sigue funcionando con un `DeprecationWarning`; el formato por defecto es JSON.
- `ConfigManager` y `ConnectionManager`: envoltorios de la interfaz anterior sin uso interno. Usa `EnvConfigManager(...).get_db_config()` y `create_connector`. Siguen funcionando con un `DeprecationWarning`.
- `EnvConfigManager.get_logging_config()`, `get_security_config()`, `get_advanced_config()` y `get_all_config()`: devolvían valores fijos que nada aplica (`connection_timeout: 30` no limita ninguna conexión). Siguen devolviendo lo mismo, con un `DeprecationWarning`.

### Removed

- `SOURCE_SYSTEM_VERSION` y `SOURCE_ENVIRONMENT` dejan de ser opciones: se leían, pero ninguna salida las usó nunca. Si están definidas, `extract` y `dictionary` avisan que no tienen efecto. En la librería, `EnvConfigManager.get_generation_config()` sigue devolviendo `source_system.version` y `source_system.environment` por compatibilidad, con un `DeprecationWarning` si las variables están definidas; `RETIRED_VARIABLES` y `retired_warnings()` dicen cuáles.
- El archivo `CNAME`: con la publicación desde GitHub Actions, el dominio se configura en Settings → Pages.
- `PyMySQL` de los extras `mysql` y `all-db`: el conector usa `mysql-connector-python` y nunca lo importaba (N8).
- `scavengr/utils/README.md`: repetía, con datos que ya no eran ciertos (el logger raíz, prefijos `[INFO]`), lo que documenta el docstring de `setup_logging`, ahora en la referencia de la API.
- `scripts/publish.ps1`, `scripts/cleanup-release.ps1` y `scripts/README.md`: publicaban desde el equipo del autor con un token de PyPI, detectaban la rama protegida con `git push --dry-run` (que no ve las reglas del servidor, así que con el rol de administrador habrían empujado el release a `main` sin pasar el CI) y hacían `git add .`. Su README describía pasos que el script no hacía. Los reemplaza `publish.yml`.

### Fixed

- `connector.py` fallaba al importarse si faltaba el driver de un motor (M4).
- La caché de metadatos no vencía exactamente al cumplir su TTL (M4).
- Pruebas que dependían del entorno: escribir en `C:\Windows\System32` y tener pyodbc instalado (M4).
- `close()` de los conectores imprimía en la consola si fallaba el cierre y dejaba la conexión marcada como abierta. Ahora deja un aviso en el log y la libera igual (M1).
- El docstring de `ValidationError` documentaba un parámetro que la clase no declara, y eso rompía el build de la documentación (N9).
- Los conectores ignoraban `DB_PORT` y `DB_DRIVER`: se conectaban al puerto por defecto del motor, aunque ahí hubiera otra base, y en SQL Server siempre con el driver `SQL Server`. Ahora los dos llegan al driver, y en SQL Server el puerto va en `SERVER=host,puerto` (C1).
- En SQL Server, un `;`, `=` o llave en la contraseña, el usuario, la base o el host cortaba la cadena ODBC: el usuario `lector` con contraseña `Lect0r!;x=1` no podía entrar, y un valor como `x;Trusted_Connection=yes` añadía atributos a la conexión. Ahora esos valores van escapados entre llaves (A6).
- En una consola Windows con cp1252, `scavengr --help` y la ayuda de `extract`, `validate`, `report` e `init` terminaban con `UnicodeEncodeError` por los emojis y las flechas. La ayuda ya no los usa, y lo que la consola no puede mostrar sale como `?` (N2).
- En Windows, al redirigir la salida de errores (`2> errores.txt`) o pasar la salida por un pipe en PowerShell, los acentos llegaban rotos ("configuraci¾n"): Python escribía en la página ANSI (cp1252) y PowerShell lee lo que escribe un programa con la página de la consola (cp850 en español). Ahora la CLI escribe en la página de la consola, y con la consola en UTF-8 (`[Console]::OutputEncoding = [Text.Encoding]::UTF8` o `chcp 65001`) escribe UTF-8; la guía de comandos explica el caso de `>` en PowerShell 7.4+ y en `cmd`, que guardan los bytes sin convertir. `PYTHONIOENCODING`, `PYTHONUTF8=1` y `-X utf8` siguen mandando, y quien llama a `main()` con su propio stdout lo recibe sin cambios (N29).
- Los avisos de visibilidad (valores por defecto que no se ven sin `VIEW DEFINITION` en SQL Server, ninguna tabla o ninguna llave primaria visible) salían solo en la consola y en el resultado: quien recibía el DBML no sabía que estaba incompleto. Ahora van también comentados al inicio del DBML, bajo `// Avisos de visibilidad: este DBML puede estar incompleto.` (N30).
- Las rutas con variables de entorno no se expandían: `scavengr extract -o "%USERPROFILE%\Desktop\esquema.dbml"` desde PowerShell (que no expande `%VAR%`) creaba una carpeta llamada `%USERPROFILE%` en el directorio actual. Ahora `-i`, `-o`, `--env-file`, `SCAVENGR_CACHE_DIR` y `SCAVENGR_CONFIG_DIR` expanden `%VAR%` (en Windows), `$VAR`, `${VAR}` y `~`, y una variable sin definir es un error que la nombra, nunca una carpeta con su nombre (N31).
- En SQL Server, si el driver ODBC de `DB_DRIVER` no estaba instalado, el error era el del administrador de ODBC ("IM002 Data source name not found…"), que no dice qué falta. Ahora `extract` lo dice antes de conectar, nombra los drivers de SQL Server instalados y remite a `scavengr info` (N32).
- La nota del `Project` del DBML mezclaba tabuladores y espacios en la sangría; ahora todas sus líneas usan espacios (N33).
- `EnvConfigManager` imprimía en la consola al cargarse, y la ayuda de configuración salía aunque las variables vinieran del proceso (M1).
- `report` escribía JSON con cualquier extensión que no fuera `.xlsx` (`-o informe.csv` daba un JSON llamado `.csv`), y sin openpyxl escribía JSON dentro del `.xlsx`. Ahora solo acepta `.xlsx` y `.json`; con otra extensión, o sin openpyxl, falla sin escribir nada (N6).
- El JSON de `dictionary` llevaba BOM, que el estándar JSON (RFC 8259) no permite y que hace fallar a lectores como `json.load` con UTF-8. Ahora va en UTF-8 sin BOM; el CSV lo conserva porque Excel lo necesita para los acentos (N10).
- `OutputWriter` imprimía dos líneas en la consola al importarse si faltaba openpyxl, y sus errores de escritura eran `Exception` genéricas. Ya no imprime (el error sale al intentar exportar a Excel) y lanza `ProcessingError`, con el error original en `__cause__` (M1).
- Llaves foráneas en PostgreSQL: se leían de `information_schema`, que pierde las FK entre esquemas y empareja mal las columnas, y se asociaban a la tabla solo por su nombre. En el laboratorio faltaba `ventas.pedidos → public.clientes`, `rrhh.empleados` apuntaba a `public.clientes` y la FK compuesta salía como 4 refs cruzadas. Ahora salen de `pg_constraint`, con esquema, una por restricción y con las columnas en orden; MySQL y SQL Server también (C2).
- En SQL Server, `extract` leía la fila de FK con los campos corridos: el nombre de la restricción quedaba como tabla y el esquema como columna (N1).
- `validate` y `report` contaban 0 relaciones en un DBML con FK dentro de las columnas (`[ref: > ...]`); solo contaban las líneas `Ref:` (N12).
- `dictionary` asignaba a cada columna de una FK compuesta la primera columna de destino; ahora cada una recibe la suya, y `validate` revisa todas las columnas de la FK.
- Con un usuario de solo lectura, PostgreSQL no mostraba ninguna PK (`information_schema` oculta las restricciones de las tablas de otro dueño) y la extracción terminaba en éxito. Ahora las PK salen de `pg_constraint` y el usuario `lector` del laboratorio ve las mismas 5 PK que el dueño; si no se ve ninguna, `extract` lo avisa. En MySQL, la PK se asociaba a la tabla solo por su nombre (C3).
- En SQL Server, un usuario sin `VIEW DEFINITION` extraía sin los valores por defecto de las columnas y nada lo decía. Ahora `extract` avisa y nombra las columnas afectadas (N11).
- La conexión no se abría en modo de solo lectura: con un usuario con permisos, una consulta que escribiera habría escrito. Ahora PostgreSQL (`set_session(readonly=True)`) y MySQL/MariaDB (`SET SESSION TRANSACTION READ ONLY`) rechazan cualquier escritura; si el servidor no acepta el modo, la extracción sigue y lo avisa. SQL Server no tiene sesión de solo lectura: `extract` avisa, en un recuadro de seguridad, si el usuario tiene permisos de escritura (N15).
- `mypy scavengr` (modo estricto) termina sin errores, con o sin los drivers de base de datos instalados.
- La clave de la caché no incluía el puerto ni el usuario: dos instancias en el mismo host, o un administrador y un usuario de solo lectura de la misma base, compartían la caché. Además se guardaba con pickle en el directorio de trabajo, las entradas vencidas no se borraban nunca y `MetadataCache.clear()` borraba cualquier archivo de la carpeta, no solo los suyos (M3).
- Comentarios `# nosec` con texto libre en `scanners.py` y `metadata_cache.py`: bandit tomaba cada palabra como el ID de una regla y llenaba la salida de avisos.
- `dictionary` dejaba vacíos la máscara, los criterios de calidad o el tipo de relación de una columna cuando el servicio que los calcula fallaba, sin avisar. Ahora el campo queda vacío pero el resultado lo dice (N16).
- `ConfigManager` se tragaba los errores de configuración (`load_config` devolvía `{}`, `get_available_connections` devolvía `[]`) y `get_db_config` los convertía en `KeyError`; ahora lanzan `ConfigError`. `validate_connection_config` exigía claves `DB_TYPE`, `DB_NAME`… que la configuración normalizada no tiene, así que rechazaba toda configuración real: ahora acepta `type`, `host`, `name`, `user` y `password` (y los nombres antiguos) (N17).
- Los índices se asociaban a la tabla solo por su nombre: con dos `clientes` en esquemas distintos, cada una recibía los índices de la otra (`clientes_email_key` aparecía en `rrhh.clientes`), y en SQL Server las PK de ambas, listadas como índices, caían en las dos tablas. Ahora cada índice va solo en su tabla, por `(schema, table)`, y SQL Server deja de listar la PK como índice, como PostgreSQL y MySQL. El DBML de SQL Server del laboratorio pasa a ser válido para el parser oficial (A2).
- Índices: en PostgreSQL, un índice por expresión salía vacío (`()`), y por eso el parser oficial rechazaba el DBML; ahora sale la expresión entre comillas invertidas (`` (`lower(estado::text)`) ``). En MySQL y MariaDB las columnas salían corridas (`idx_cli_estado` como `(id, estado)` en vez de `(cliente_id, estado)`) y todos los índices quedaban como `unique`; ahora salen en su orden, `unique` solo donde lo es, y los índices funcionales de MySQL 8 como expresión. En PostgreSQL y SQL Server, las columnas de `INCLUDE` se listaban como parte del índice y ya no. Los tipos de MySQL y MariaDB llevan su longitud y precisión (`varchar(255)`, `decimal(12,2)`). El parser de DBML lee las expresiones aunque tengan comas o paréntesis, y los índices seguidos de un comentario `//`. El DBML de los tres motores del laboratorio es válido para el parser oficial, también con el usuario de solo lectura (A3).
- En SQL Server, los tipos perdían su longitud y precisión: `varchar` en vez de `varchar(255)`, `nvarchar` en vez de `nvarchar(max)`, `decimal` en vez de `decimal(12,2)`. Ahora salen completos, también `datetime2(n)`, `time(n)` y `datetimeoffset(n)` (N18).
- `validate` aprobaba DBML que el parser oficial rechaza: en el laboratorio, el DBML de PostgreSQL con un índice vacío y el de SQL Server con un índice sobre una columna de otra tabla daban 0 errores. Ahora revisa la gramática completa con pydbml (con línea y columna) y además informa, todos de una vez, las tablas y columnas repetidas, las tablas sin columnas, los índices vacíos o con columnas que no existen y las relaciones de una columna hacia sí misma. Las relaciones se resolvían también por el nombre corto de la tabla (`clientes` encontraba `rrhh.clientes`); ahora un nombre sin esquema es de `public`, como en DBML (A4).
- `extract` omitía en silencio una FK de una columna hacia sí misma (`FOREIGN KEY (id) REFERENCES t(id)`), que los motores aceptan y DBML no. Ahora la conserva en el modelo, la escribe comentada al final del DBML (`// Ref fk_misma: rrhh.emp.id > rrhh.emp.id`) y lo avisa en `ExtractionResult.warnings`. Además comparaba los nombres sin distinguir mayúsculas, y en PostgreSQL `"Id"` e `id` son columnas distintas (A4).
- Una FK desde o hacia una tabla que no estaba en la extracción (sin permiso para verla) dejaba el DBML inválido sin aviso. Ahora va comentada al final del DBML y se avisa (N19).
- Una PK o un índice de una tabla o columna que el usuario no ve se descartaba, y el resumen contaba el índice igual. Ahora van comentados al final del DBML y se avisan (N20).
- Un tipo de índice que DBML no admite (`gin`, `gist`, `clustered`, `fulltext`…) desaparecía; ahora va en la nota del índice: `note: 'tipo en la base: gin'` (N21).
- Un valor por defecto con comilla invertida dejaba el DBML inválido. Ahora va como comentario en su columna y se avisa (N22).
- Un nombre de tabla o columna con comillas dobles dejaba el DBML inválido (`"user\"name"`, que DBML no admite). Ahora va con comilla simple, el nombre original en su nota y un aviso (N23).
- El parser ignoraba las referencias en formato largo (`Ref nombre { a.b > c.d }`) y no leía `default` ni `note` de las columnas. Ahora las lee, y `dictionary` y `report` avisan de los bloques que no usan (`Enum`, `TableGroup`, `Note`, `Records`) (N24).
- La expresión de un índice funcional de MySQL 8 perdía sus comillas invertidas sin rastro; ahora la original va en la nota del índice (N25).
- Las vistas, las tablas particionadas padre, las tablas foráneas, las tablas sin columnas, los comentarios, las funciones, los procedimientos y los triggers no se extraían y nada lo decía. Ahora `extract` avisa cuántos hay y el DBML los lista al inicio (N26).
- Clasificador de sensibilidad: en el benchmark del laboratorio detectaba 15 de 55 columnas con datos personales (27 %) y marcaba 5 de 10 columnas no sensibles (`fe`, `genero_producto` e `ips_count` como CRÍTICO). No separaba camelCase ni PascalCase, le faltaban términos como `email`, `telefono`, `nombre`, `documento` y `salario`, y coincidía con fragmentos cortos. Ahora separa el nombre en palabras, ignora las tildes, compara palabras completas, deja que el término más largo mande (`direccion_ip` es una IP, no una dirección) y descarta una coincidencia si el contexto dice que la columna no es de una persona, explicándolo en las observaciones. Tarjetas y CVV pasan a CRÍTICO. Resultado: 55 de 55 y 0 falsos positivos. Una prueba de trinquete impide que el recall baje (C5 parcial).
- Un DBML guardado con BOM (como lo escriben `Set-Content -Encoding utf8` en Windows PowerShell 5.1 y algunos editores de Windows) se leía sin ninguna tabla: `validate` lo daba por válido con 0 tablas y `dictionary` y `report` salían vacíos, sin error. Ahora se lee igual que sin BOM (N27).
- Las salidas de texto (DBML, JSON del diccionario y del informe, `.env` de `init` y la caché) se escribían con el fin de línea del sistema: CRLF en Windows. El mismo esquema daba un DBML de otro tamaño en Windows que en Linux, y en git aparecía como distinto. Ahora se escriben con LF en todos los sistemas; el CSV del diccionario sigue con CRLF en todos, como pide el estándar CSV (RFC 4180) (N28).
- Los ejemplos de salida de `extract`, `dictionary` y `report` en la documentación eran anteriores a C4 y a la sesión de solo lectura (30 columnas en vez de 33, sin la línea de solo lectura); ahora son los de una ejecución real.
- El parser de DBML descartaba sin aviso las columnas entre comillas, que el mismo formatter escribe para los nombres camelCase: en el laboratorio, `dictionary` y `report` recibían 30 de 33 columnas en PostgreSQL, 13 de 14 en MariaDB y 18 de 21 en SQL Server, justo las de datos personales (`FechaNacimiento`, `numeroDocumento`, `correoElectronico`). Ahora lee nombres de tabla y de columna entre comillas, tipos entre comillas (`"int(10) unsigned"`), con espacios entre paréntesis (`decimal(12, 2)`) o arreglos (`text[]`). Los atributos se separan respetando cadenas, así que `pk` o `not null` dentro de una nota o un default ya no cuentan, y una `}` dentro de una cadena o una nota de varias líneas ya no corta la tabla (C4).
- `validate` avisaba, en tablas que creía de PostgreSQL, que un identificador camelCase "sera escapado automaticamente" y que un tipo con espacios "sera normalizado automaticamente". `validate` lee un DBML existente y no arregla nada, y esos nombres y tipos entre comillas son DBML válido: los avisos ya no salen.
- **Seguridad:** `DatabaseConnector.execute_query` hacía `commit` de cualquier consulta que no empezara por `SELECT`: quien usara la librería podía escribir en la base con él, y en SQL Server ninguna sesión de solo lectura lo frenaba. Ahora solo ejecuta consultas que empiezan por `SELECT` (después de espacios y comentarios), nunca confirma la transacción y rechaza lo demás sin llegar al motor. Scavengr ya solo hacía consultas de lectura.
- `dictionary` con un archivo que no existe decía `Entrada no encontrado` (ahora `Archivo DBML no encontrado`, como `validate`), y con uno vacío, `esta vacio` sin tildes. Los resúmenes de `extract`, `validate`, `dictionary` y `report` y las recomendaciones del informe decían `1 tablas`, `1 columnas`, `1 relaciones` o `1 entradas`.
- `GenerateReport()` sin argumentos escribía `version_scavengr: "0.0.1"` en el informe; ahora, la versión del paquete. Sin `_version.py` (una copia sin instalar), el paquete decía `0.0.1` y la CLI `unknown`: los dos dicen `unknown`.
- Documentación: ejemplos de salida que no eran de una ejecución real (un host inventado, un aviso de máscara que ninguna ejecución produce, un error de conexión de cinco líneas mostrado en una), tamaños y salidas de `cache info` y `--verbose` desactualizados, `MASCARA` descrita como "máscara para ocultar el dato" (es una máscara de formato) y docstrings que no coincidían con el código: versiones por módulo que no eran la del paquete, un caso de uso `InitConfiguration` que no existe, la forma de las filas de los escáneres, interfaces que ningún adaptador implementa y ejemplos con resultados falsos.
- La API pública lanzaba `ValueError`, `RuntimeError`, `ImportError` y `PermissionError` donde la regla del proyecto pide excepciones que hereden de `ScavengrError`. Ahora lanza `UnsupportedSource` (motor o conector no soportado), `InvalidDBML` (DBML vacío o ilegible, con la causa en `__cause__`; antes el aviso de archivo vacío salía envuelto en "Error al parsear"), `InvalidSchema`, `MissingDependency` (el mensaje dice qué extra de Scavengr instalar), `NotWritable` e `InvalidFormatError`. Cada una hereda también de la excepción de Python que reemplaza, así que quien la capturaba no nota el cambio; por la misma razón, `scavengr.utils.FileNotFoundError` hereda ahora del `FileNotFoundError` de Python. Lo detectó el revisor de la puerta de la Fase 0 (M1).

## [0.0.4.post1] - 2025-11-20

Mismo commit que 0.0.4 (`d299eb7`), publicado otra vez en PyPI el mismo día.

## [0.0.4] - 2025-11-20

### Added

- Caché de metadatos (`infrastructure/cache/metadata_cache.py`) con las opciones `extract --cache` y `--force-refresh`. Guarda con pickle en `.scavengr_cache/` y vence a las 24 horas.
- El parser de DBML lee los bloques `indexes`, incluidos los índices sin columnas (`() [type: primary]`). Antes los saltaba.
- Advertencias de calidad en `validate`: tablas sin PK o sin columnas, esquema vacío, índices de MySQL sin columnas, identificadores camelCase y tipos con espacios en PostgreSQL, y referencias de una columna a sí misma en SQL Server.
- 283 pruebas (274 unitarias y 9 de integración), todas con mocks, con 75 % de cobertura medida en la auditoría.
- Documentación con MkDocs en `docs/`, la página de inicio `index.html`, `DEPLOYMENT.md`, `.github/BRANCH_PROTECTION_GUIDE.md`, este CHANGELOG y el dominio `scavengr.jsonrivera.dev` (`CNAME`).
- `scripts/publish.ps1` para publicar versiones (detecta protecciones de rama y propone la versión a partir de los tags) y `scripts/cleanup-release.ps1` para deshacer un release.
- Configuración de pre-commit con black, isort y flake8.

### Fixed

- `validate` fallaba con `'NoneType' object has no attribute 'upper'` cuando un índice tenía `index_type=None`.

### Notas

Las versiones anteriores de este CHANGELOG describían seis workflows de GitHub Actions (`test`, `lint`, `security`, `docs`, `release` y un orquestador), escaneo con CodeQL, despliegue de la documentación con MkDocs a una rama `gh-pages` y un archivo `code-evaluation-v010.md`. Nada de eso llegó al repositorio en esta versión: el único CI es el de la 0.0.5 y GitHub Pages publica la rama `main` tal cual. También decía 282 pruebas, divididas en 151 unitarias y 131 de integración; la cifra real es la de arriba.

## [0.0.3] - 2025-10-09

### Added

- Comando `init` para crear el `.env` local o `~/.scavengr.env` (`--global`).
- Archivo de configuración global `~/.scavengr.env`, que se suma a `.env.local` y `.env`.
- `python -m scavengr`.
- Guía de logging ampliada en `scavengr/utils/README.md`.

### Changed

- El informe de `report` pasa de la CLI a su propio caso de uso, `application/report.py`.

## [0.0.2] - 2025-10-09

### Changed

- README con las instrucciones de instalación desde PyPI y las insignias. Sin cambios de código.

## [0.0.1] - 2025-10-08

Primera versión publicada.

### Added

- Comandos `extract`, `validate`, `dictionary` y `report`, con argparse. `extract` acepta `--env-file`.
- Lectura de metadatos de PostgreSQL, MySQL/MariaDB y SQL Server, y salida en DBML.
- `validate`: revisa que el DBML se pueda parsear, que las tablas tengan columnas y que las relaciones apunten a columnas que existen.
- `dictionary`: diccionario de datos de 19 campos por columna en Excel, CSV o JSON, con la sensibilidad (`BAJO`, `MEDIO`, `ALTO`, `CRÍTICO`) decidida por el nombre de la columna.
- `report`: Excel de 5 hojas (Resumen General, Calidad de Datos, Tipos de Datos, Seguridad y Recomendaciones) con una puntuación de calidad de 4 dimensiones: completitud, integridad referencial, consistencia de nombres y documentación.
- Configuración desde `.env.local` y `.env` (`EnvConfigManager`).
- Capas `core`, `application`, `infrastructure`, `config` y `utils`: entidades (`DatabaseSchema`, `Table`, `Column`, `Relationship`, `Index`), interfaces (`IMetadataScanner`, `IParser`, `IFormatter`, `IExporter`), servicios de dominio (sensibilidad, descripciones, regex, máscaras, ejemplos, criterios de calidad, módulos, relaciones, observaciones y estadísticas), `OutputWriter` y las excepciones `ScavengrError`, `FileNotFoundError`, `InvalidFormatError`, `ProcessingError` y `ValidationError`.
- Logging con colores ANSI.
- Dependencias: `python-dotenv` y `openpyxl`, y los drivers de cada motor como extras (`postgres`, `mysql`, `mssql`, `all-db`). Python 3.8+.

[Unreleased]: https://github.com/JasRockr/Scavengr/compare/v0.0.5...HEAD
[0.0.5]: https://github.com/JasRockr/Scavengr/compare/v0.0.4.post1...v0.0.5
[0.0.4.post1]: https://github.com/JasRockr/Scavengr/compare/v0.0.4...v0.0.4.post1
[0.0.4]: https://github.com/JasRockr/Scavengr/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/JasRockr/Scavengr/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/JasRockr/Scavengr/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/JasRockr/Scavengr/releases/tag/v0.0.1
