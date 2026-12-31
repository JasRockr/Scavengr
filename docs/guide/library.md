# Usar Scavengr desde Python

Todo lo que hace la CLI también se puede hacer desde Python, con la fachada `import scavengr as sg`: cinco funciones, una por paso.

| Función | Qué hace | Devuelve |
| --- | --- | --- |
| `sg.scan(...)` | Lee la base, en solo lectura | El catálogo (`sg.Catalog`) |
| `sg.load(ruta)` | Lee un DBML o un catálogo JSON | El catálogo |
| `sg.export(catalogo, ruta)` | Escribe el DBML (`.dbml`) o el catálogo (`.json`) | `sg.ExportResult` |
| `sg.dictionary(entrada, ruta)` | Escribe el diccionario (`.xlsx`, `.csv` o `.json`) | `sg.DictionaryResult` |
| `sg.report(entrada, ruta)` | Escribe el informe (`.xlsx` o `.json`) | `sg.ReportResult` |

`entrada` es el catálogo o la ruta de un DBML o de un catálogo JSON. El paquete trae sus tipos (`py.typed`): un proyecto que usa la fachada pasa `mypy --strict`.

## Un ejemplo completo

`examples/demo.py`, en el repositorio, escanea una base y exporta el DBML y el catálogo:

```python
import sys

import scavengr as sg

catalogo = sg.scan(env_file=sys.argv[1] if len(sys.argv) > 1 else None)
fuente = catalogo.source
print(f"{fuente.engine} {fuente.database}: {len(catalogo.tables)} tablas")
for aviso in catalogo.warnings:
    print(f"Aviso [{aviso.code}]: {aviso.message}")
for ruta in ("esquema.dbml", "esquema.json"):
    salida = sg.export(catalogo, ruta)
    print(f"{salida.path}: {salida.format}, {salida.file_size} bytes")
```

Contra el PostgreSQL del laboratorio, con el usuario de solo lectura:

```text
$ python examples/demo.py pg.env
postgresql scv: 9 tablas
esquema.dbml: dbml, 4840 bytes
esquema.json: json, 15896 bytes
```

El DBML pesa un poco menos que el de `scavengr extract`, que llama al bloque `Project` con el sistema de origen del `.env`: aquí lleva el nombre de la base. `project_name=` lo cambia.

Después, el diccionario y el informe, desde el catálogo o desde un archivo:

```python
import scavengr as sg

catalogo = sg.load("esquema.json")
diccionario = sg.dictionary(catalogo, "diccionario.xlsx")
print(diccionario.entries_count, diccionario.format, diccionario.sensitivity_counts)
informe = sg.report("esquema.dbml", "informe.json")
print(informe.tables_analyzed, informe.quality_score)
```

```text
38 excel {'CRÍTICO': 3, 'ALTO': 11, 'MEDIO': 0, 'BAJO': 24}
9 46.22
```

`diccionario.confidence_counts` dice cuántas columnas quedaron con cada confianza (en el laboratorio, `{'alta': 19, 'media': 18, 'baja': 1}`). El catálogo de `sg.scan` ya trae la sensibilidad de cada columna en `columna.classification` (ver [Catálogo](catalog.md#forma)).

## De dónde sale la conexión

`sg.scan` acepta:

- nada: la misma configuración que la CLI (las variables del proceso, `.env.local`, `.env` y `~/.scavengr.env`; ver [Configuración](configuration.md));
- `env_file="lector.env"`: solo ese archivo, más las variables del proceso;
- una URL de SQLAlchemy, en texto o como `sqlalchemy.engine.URL`: `sg.scan("postgresql://lector:clave@localhost:5433/scv")`. El driver lo elige Scavengr (psycopg2, mysql-connector o pyodbc). Una contraseña con `@`, `:`, `/` o `%` va codificada (`urllib.parse.quote(clave, safe="")`). En SQL Server, la query lleva `driver`, `Encrypt` y `TrustServerCertificate`; `odbc_connect` no se acepta, porque lleva la contraseña dentro de una cadena que se mostraría al imprimir la URL;
- el diccionario de configuración, con las claves de `EnvConfigManager.get_db_config()` (`type`, `host`, `port`, `name`, `user`, `password`…);
- un `Engine` de SQLAlchemy propio: se usa tal cual y no se cierra.

Con la URL, la configuración o el `.env`, la sesión se abre en solo lectura en PostgreSQL y MySQL/MariaDB, como con `scavengr extract`, y la contraseña nunca va a los logs ni a los mensajes de error. `progress=` recibe el paso en curso (`"Leyendo columnas…"`) para mostrarlo.

## Errores y avisos

Si un paso no se puede hacer, la función lanza una excepción que hereda de `sg.ScavengrError`, con el mensaje de la CLI: `sg.ConfigError`, `sg.ConnectionFailed`, `sg.MissingDependency`, `sg.FileNotFoundError`, `sg.InvalidDBML` (con la línea y la columna), `sg.InvalidCatalog`, `sg.InputTooLarge`, `sg.InvalidFormatError`, `sg.NotWritable` o `sg.ProcessingError`:

```python
try:
    sg.report(catalogo, "informe.csv")
except sg.InvalidFormatError as error:
    print(type(error).__name__, error)
```

```text
InvalidFormatError Formato no soportado: .csv. Formatos válidos: .xlsx, .json
```

Lo que sale bien pero incompleto no es un error: va en los avisos. `catalogo.warnings` dice qué no se pudo ver (con un código estable, ver [Catálogo](catalog.md#avisos-y-objetos-no-extraidos)); `ExportResult.warnings`, lo que el DBML dejó comentado; `DictionaryResult.warnings` y `ReportResult.warnings`, los avisos del catálogo que afectan su salida.

Los riesgos de la conexión se avisan con `sg.ScavengrSecurityWarning` (una `UserWarning`), que Python muestra por defecto. En SQL Server, que no tiene sesión de solo lectura, con un usuario que puede escribir:

```text
<string>:3: ScavengrSecurityWarning: El usuario de la conexión puede escribir en la base (INSERT, UPDATE, DELETE, ALTER, CREATE TABLE). Scavengr solo ejecuta consultas de lectura sobre el catálogo y no modifica datos, pero SQL Server no permite abrir la sesión en modo de solo lectura. Usa un usuario de solo lectura (db_datareader).
```

También avisa si un `Engine` propio no abrió la sesión en solo lectura. Para que un aviso corte el programa: `warnings.simplefilter("error", sg.ScavengrSecurityWarning)`.

## Reglas de clasificación

La sensibilidad de cada columna sale de paquetes de reglas en YAML (formato `scavengr.rules/v1`) que vienen con Scavengr y se cargan en este orden:

| Paquete | Qué trae |
| --- | --- |
| `base` | Credenciales de acceso, información comercial reservada, la categoría por defecto y las palabras que indican que una columna no describe a una persona |
| `co-ley1581` | Datos sensibles, personales, financieros, indirectos y públicos según la Ley 1581 de 2012, la Ley 1266 de 2008 y el Decreto 1377 de 2013 |
| `pci` | Datos de tarjetas de pago (PCI DSS v4.0.1) |
| `gdpr` | No crea categorías: suma a las de `co-ley1581` las citas del RGPD y de la LOPDGDD |

`SensitivityAnalyzerService` usa los cuatro; con `rules=` recibe otra combinación. Por ejemplo, solo las citas colombianas:

```python
from scavengr.core.services import SensitivityAnalyzerService
from scavengr.rules import BUILTIN_PACKAGES, build_rules, builtin_package

print(BUILTIN_PACKAGES)

svc = SensitivityAnalyzerService()  # los cuatro paquetes
r = svc.analyze_sensitivity("religion")
print(r["nivel"], "|", r["normativa"])

solo_colombia = build_rules([builtin_package(n) for n in ("base", "co-ley1581", "pci")])
r = SensitivityAnalyzerService(rules=solo_colombia).analyze_sensitivity("religion")
print(r["nivel"], "|", r["normativa"])
```

```text
('base', 'co-ley1581', 'pci', 'gdpr')
CRÍTICO | Ley 1581 de 2012, art. 5 (datos sensibles) y art. 6 (su tratamiento está prohibido salvo excepciones, como la autorización explícita del titular); RGPD art. 9; LOPDGDD (España) art. 9
CRÍTICO | Ley 1581 de 2012, art. 5 (datos sensibles) y art. 6 (su tratamiento está prohibido salvo excepciones, como la autorización explícita del titular)
```

`classify()` da la clasificación con su confianza (de 0 a 1: alta desde 0,8, media desde 0,5) y la explicación de cada paso; con el nombre de la tabla aplica además su contexto:

```python
from scavengr.core.services import SensitivityAnalyzerService

svc = SensitivityAnalyzerService()
for columna, tabla in [("nro_doc", "clientes"), ("nombre", "productos"), ("c1", "t")]:
    c = svc.classify(columna, tabla)
    print(f"{tabla}.{columna}: {c.level}, confianza {c.confidence} ({c.confidence_label})")
    print(f"  {c.explanation}")
```

```text
clientes.nro_doc: ALTO, confianza 0.9 (alta)
  Coincide con «numero documento» (Dato personal (Ley 1581 de 2012, art. 3, lit. c), paquete co-ley1581); «nro» se leyó como abreviatura de «numero»; «doc» se leyó como abreviatura de «documento».
productos.nombre: BAJO, confianza 0.75 (media)
  Coincide con «nombre», pero la tabla «productos» no describe personas («producto»).
t.c1: BAJO, confianza 0.4 (baja)
  Ningún término de las reglas coincide con el nombre.
```

La confianza resume qué tan directa fue la evidencia, no es una probabilidad: sube con la parte del nombre que explica el término y con una tabla de personas, y baja con cada abreviatura, plural o palabra partida que hubo que interpretar. Un nombre opaco (`c1`) queda en BAJO con confianza baja: puede esconder cualquier cosa. `analyze_sensitivity()` devuelve lo mismo como diccionario, con `confianza`, `confianza_etiqueta` y `explicacion`.

Si una columna coincide con dos categorías del mismo nivel, gana la de mayor `priority`; a igual prioridad, la que se cargó primero. Si dos términos se solapan, manda el más largo; por eso la categoría por defecto también tiene términos, los usos no sensibles de palabras sensibles (`palabra clave`, `huella carbono`). `base` trae además las abreviaturas (`abbreviations`), las tablas que no describen personas (`non_personal_tables`, que anulan las categorías con `about_person`) y las que sí (`person_tables`, que ganan si la tabla tiene de las dos). Para sumar reglas propias (términos de tu dominio, categorías, términos que en tu base no son sensibles), `sg.scan`, `sg.dictionary` y `sg.report` aceptan `rules=`: un archivo, una lista de archivos o un `RuleSet` de `scavengr.rules.load_rules`. El formato, la CLI (`--rules`), el `.env` (`SCAVENGR_RULES`) y los límites de seguridad están en [Reglas de clasificación](rules.md).

`sg.scan(sample=True)` activa el muestreo de valores (apagado por defecto): lee hasta 1000 filas por tabla con un tiempo límite de 5 s, y `sample=sg.SampleOptions(rows=..., timeout=...)` cambia los límites (hasta 10 000 filas y 60 s). Guarda solo conteos de patrones en `columna.classification.evidence`, nunca valores, y lo que no pudo leer va en los avisos con el código `sample_incomplete`. Necesita permiso `SELECT` sobre las tablas; el detalle está en [Muestreo de valores](commands.md#muestreo-de-valores).

## Nombres de versiones anteriores

`from scavengr import DBMLParser` (y `DBMLFormatter`, `OutputWriter`, `DatabaseConnector`, `MetadataScanner`, `EnvConfigManager` y las entidades `Column`, `Table`, `Relationship`, `Index`, `DatabaseSchema`) sigue funcionando en la 0.5, con un `DeprecationWarning` que dice qué usar; se quita en la 0.6:

```text
DeprecationWarning: scavengr.DBMLParser está obsoleto en el primer nivel del paquete y se quita en la 0.6: usa scavengr.load, o impórtalo de scavengr.infrastructure.parsers.DBMLParser.
```

Para mypy esos nombres ya no existen: solo la API pública tiene tipos, así que usarlos, o una errata como `sg.scaan`, es un error de tipos y no un `Any`.

Mientras Scavengr esté en alfa (antes de la 1.0), la API de Python puede cambiar en cualquier versión menor; cada cambio va en el [CHANGELOG](../changelog.md) con cómo migrar.

La referencia completa está en [API Reference](../api/fachada.md).
