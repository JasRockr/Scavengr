# Catálogo (`scavengr.catalog/v2`)

El catálogo son los metadatos de una base en JSON: tablas, columnas, llaves, restricciones e índices, más lo que no se pudo ver o extraer. Es el formato que Scavengr usa por dentro y el que puede leer otro programa. Desde la 0.6 lleva también la sensibilidad sugerida de cada columna, con su confianza y su explicación. v2 es extensible: crece con campos opcionales sin cambiar de versión, y un programa que entiende `scavengr.catalog/v2` sigue entendiendo cualquier catálogo v2 (ver [Versiones del contrato](#versiones-del-contrato)).

El JSON Schema está publicado en <https://scavengr.jsonrivera.dev/schemas/catalog/v2.json>; el de v1, el de la 0.5, sigue en <https://scavengr.jsonrivera.dev/schemas/catalog/v1.json>.

## Cómo obtenerlo

`extract` lee la base con SQLAlchemy Inspector y arma el catálogo; el DBML sale de ese mismo catálogo. Con una salida `.json`, escribe el catálogo en lugar del DBML (contra el PostgreSQL del laboratorio):

```text
$ scavengr extract --env-file pg.env -o esquema.json
Configuración cargada desde: pg.env
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
Catálogo generado: esquema.json (9 tablas, 38 columnas, 4 relaciones, 15,896 bytes)
```

El recuento de tablas incluye las que no tienen columnas visibles, que el DBML deja comentadas. Lo no extraído se avisa igual que con el DBML; va en `unextracted` del catálogo. El JSON va compacto, en una línea: así pesa cerca de la mitad (con 100 000 columnas, unos 34 MiB en lugar de 57). Para leerlo a mano, `python -m json.tool esquema.json`.

Desde Python, `sg.scan` lo devuelve y `sg.export` lo escribe (ver [Usar Scavengr desde Python](library.md)):

```python
import scavengr as sg

catalogo = sg.scan(env_file="lector.env")

print(catalogo.schema_version, catalogo.source.engine, len(catalogo.tables))
for aviso in catalogo.warnings:
    print(aviso.code, aviso.objects)

sg.export(catalogo, "catalogo.json")
```

Contra el SQL Server del laboratorio, con un usuario sin el permiso `VIEW DEFINITION`:

```text
scavengr.catalog/v2 mssql 6
hidden_defaults ['dbo.clientes.saldo', 'ventas.pedidos.estado']
```

Para leer un catálogo, `sg.load(ruta)` (o `scavengr.catalog.read_catalog_file(ruta)` y `parse_catalog(texto)`) lo valida y devuelve el objeto; si no cumple el contrato, lanza `InvalidCatalog` con el campo que falla. Lee catálogos v2 y v1 (los de la 0.5, que se leen como v2). Lee hasta 64 MiB; `max_bytes=` cambia el límite.

## Usarlo en los demás comandos

`validate`, `dictionary` y `report` aceptan el catálogo en `-i`: si el archivo termina en `.json` es un catálogo; si no, un DBML. `dictionary` y `report` dan lo mismo desde el DBML de `extract` que desde su catálogo, porque los dos llevan el mismo catálogo:

```text
$ scavengr validate -i esquema.json
Aviso: Tabla 'public.eventos' no tiene primary key definida
Aviso: Tabla 'public.eventos_2026' no tiene primary key definida
Aviso: Tabla 'ventas.items_hist' no tiene primary key definida
Catálogo válido: esquema.json (9 tablas, 4 relaciones)
3 advertencias encontradas (3 tablas sin PK)

$ scavengr dictionary -i esquema.json -o diccionario.xlsx
Diccionario generado: diccionario.xlsx (38 entradas, EXCEL, 11,186 bytes)

$ scavengr report -i esquema.json -o informe.xlsx
Informe generado: informe.xlsx (XLSX, 9 tablas, 38 columnas, calidad 46.22%)
```

`validate` revisa un catálogo contra el contrato. Una tabla sin columnas o una FK hacia una tabla de fuera no son errores, porque el catálogo los admite y los avisa.

`dictionary` y `report` repiten los avisos del catálogo que afectan su salida: lo que el usuario no pudo ver y lo que se perdió al leer un DBML editado o de otra herramienta. No repiten lo no extraído, que ya avisa `extract`, ni la nota de que un DBML externo no trae el motor, la base ni la fecha, que no cambian el diccionario. Con el DBML del usuario de solo lectura de SQL Server:

```text
$ scavengr dictionary -i sqlserver.dbml -o diccionario.xlsx
Aviso: No se ven los valores por defecto de 2 columnas (dbo.clientes.saldo, ventas.pedidos.estado): falta el permiso VIEW DEFINITION. Esos default no se extraen.
Diccionario generado: diccionario.xlsx (21 entradas, EXCEL, 9,079 bytes)
```

## Forma

Cada tabla se identifica por su esquema y su nombre, y lleva dentro sus columnas, su llave primaria, sus llaves foráneas, sus restricciones UNIQUE y sus índices. Un extracto real de la misma extracción (`ventas.pedidos`, con sus dos primeras columnas), con sangría para leerlo:

```json
{
  "schema": "ventas",
  "name": "pedidos",
  "kind": "table",
  "partition_of": null,
  "comment": null,
  "columns": [
    {
      "name": "id",
      "position": 1,
      "type": "bigint",
      "nullable": false,
      "default": null,
      "comment": null,
      "classification": {
        "level": "BAJO",
        "category": "ninguna",
        "confidence": 0.95,
        "explanation": "Coincide con «id», que el paquete base marca como no sensible.",
        "sources": [],
        "package": "base",
        "term": "id"
      }
    },
    {
      "name": "cliente_id",
      "position": 2,
      "type": "int",
      "nullable": false,
      "default": null,
      "comment": null,
      "classification": {
        "level": "BAJO",
        "category": "ninguna",
        "confidence": 0.77,
        "explanation": "Coincide con «id», que el paquete base marca como no sensible.",
        "sources": [],
        "package": "base",
        "term": "id"
      }
    }
  ],
  "primary_key": {
    "name": "PK__pedidos__3213E83F3F1E699B",
    "columns": [
      "id"
    ]
  },
  "foreign_keys": [
    {
      "name": "FK__pedidos__cliente__3B75D760",
      "columns": [
        "cliente_id"
      ],
      "referred_schema": "dbo",
      "referred_table": "clientes",
      "referred_columns": [
        "id"
      ]
    }
  ],
  "unique_constraints": [],
  "indexes": [
    {
      "name": "idx_ped_estado",
      "unique": false,
      "method": "nonclustered",
      "elements": [
        {
          "column": "cliente_id",
          "expression": null
        },
        {
          "column": "estado",
          "expression": null
        }
      ],
      "include": []
    }
  ],
  "stats": null
}
```

Las reglas:

- Las claves van en inglés, porque es un formato para otros programas; los mensajes de los avisos van en español.
- Los campos vacíos se escriben como `null`: la forma del JSON es siempre la misma.
- Las columnas de una llave primaria, una llave foránea, una restricción UNIQUE o un índice van en el orden de la restricción. En una llave foránea, `columns` y `referred_columns` se emparejan por posición.
- El tipo de cada columna es el que da el motor, con longitud y precisión (`character varying(100)`, `decimal(12,2)`).
- Un elemento de un índice es una columna o una expresión (`lower(estado::text)`), nunca las dos. Las columnas `INCLUDE` van aparte, en `include`.
- `source` dice el motor, el nombre de la base y la versión del servidor (`16.0.4295.3` en el SQL Server del laboratorio). Nunca lleva host, puerto, usuario ni contraseña: un catálogo se comparte. Tampoco lleva valores de las filas. Un catálogo que traiga una de esas claves en cualquier nivel (`host`, `port`, `user`, `password`, `secret`, `token`, `sample`…, sin importar mayúsculas, `_` ni `-`) es inválido, aunque sea una clave desconocida.
- `classification` es la sensibilidad sugerida de cada columna, que `extract` y `sg.scan` calculan al extraer con las reglas de clasificación, solo con los nombres de la columna y de su tabla: `level` (de `BAJO` a `CRÍTICO`), `category` (`personal`, `pago`, `ninguna`…), `confidence` (de 0 a 1: alta desde 0,8, media desde 0,5), `explanation`, `sources` (las citas legales, ver [Fuentes legales](../legal/fuentes.md)), `package` (el paquete de reglas) y `term` (el término que decidió, o `null`). Con `extract --sample`, `evidence` lleva lo que vio el muestreo: `sampled_rows`, `non_null` y `pattern_matches` (cuántos valores pasan cada validador: `luhn`, `nit`, `email`, `cedula`, `phone`), solo conteos y nunca valores; sin muestreo va `null` (ver [Muestreo de valores](commands.md#muestreo-de-valores)). Un catálogo de la 0.5 o leído de un DBML ajeno trae `classification` en `null`. `dictionary` y `report` la recalculan con sus reglas y con la evidencia del catálogo.
- `extracted_at` es la fecha de la extracción en UTC. Si los metadatos salieron de la caché (`--cache`), es la de la extracción que se guardó.
- Un catálogo leído de un DBML que no trae el de Scavengr puede tener `null` en `source.engine`, `source.database` y `extracted_at`: el DBML no los dice y Scavengr no los inventa. El aviso `from_dbml` lo explica (ver [Leer un DBML](#leer-un-dbml)).

- `name` es el nombre de la restricción en la base. Si quien creó la tabla no le dio uno, SQL Server lo genera con un sufijo aleatorio (`PK__pedidos__3213E83F3F1E699B`) que cambia de una instancia a otra; MySQL y MariaDB no dan nombre a la llave primaria (`null`).
- Los comentarios de tablas y columnas van en `comment`.
- `stats` está reservado para el volumen de cada tabla según las estadísticas del motor, sin leer las filas: `rows` (estimado salvo que `rows_exact` sea `true`), `data_bytes`, `index_bytes`, `total_bytes`, `source` (de dónde salieron las cifras) y `as_of` (cuándo las actualizó el motor). Lo que el motor no da va como `null`, nunca como cero. Esta versión todavía no lo llena: va `null` en todas las tablas hasta la Fase 2.

## Vistas y tablas particionadas

`kind` dice qué es cada tabla: `table`, `view`, `partitioned_table` (la tabla padre de PostgreSQL, sin datos propios), `partition` (con su padre en `partition_of`) o `foreign_table`. Contra el PostgreSQL del laboratorio, con el usuario de solo lectura:

```python
config = EnvConfigManager("pg.env").get_db_config()
catalogo = ExtractMetadata(config).execute("esquema.dbml").catalog

print(catalogo.source.engine, catalogo.source.server_version)
for tabla in catalogo.tables:
    datos = [tabla.kind, tabla.partition_of, tabla.comment]
    print(f"{tabla.schema_name}.{tabla.name}:", ", ".join(d for d in datos if d))
```

```text
postgresql 16.15
public.clientes: table, Maestro de clientes
public.eventos: partitioned_table
public.eventos_2026: partition, public.eventos
rrhh.clientes: table
rrhh.empleados: table
ventas.items: table
ventas.items_hist: table
ventas.pedidos: table
ventas.v_resumen: view
```

El DBML no tiene vistas ni tablas particionadas: van como tablas, con una nota que dice qué son (`Vista en la base`, `Tabla particionada`, `Partición de public.eventos`), y los comentarios van como notas. El ejemplo está en [Comandos](commands.md#extract).

## Avisos y objetos no extraídos

Lo que no se pudo ver va en `warnings`, con un código estable, el mensaje de la consola y los objetos afectados:

| `code` | Qué significa |
| --- | --- |
| `no_tables` | No se encontró ninguna tabla: la base está vacía o el usuario no tiene permiso para verlas |
| `no_primary_keys` | Ninguna tabla tiene llave primaria visible |
| `hidden_defaults` | Hay valores por defecto que el usuario no puede ver (en SQL Server, sin `VIEW DEFINITION`) |
| `limited_visibility` | Otra parte que no se pudo leer: el tipo propio del motor de una columna (va el de SQLAlchemy) o los elementos de un índice (el índice no va) |
| `unextracted` | La base tiene objetos que esta versión no extrae; van listados en `unextracted` |
| `fk_outside_catalog` | Una llave foránea apunta desde o hacia una tabla que no está en el catálogo |
| `hidden_statistics` | Reservado para la Fase 2: el usuario no puede ver las estadísticas de filas y tamaño (en SQL Server, sin `VIEW DATABASE STATE`) |
| `sample_incomplete` | Con `extract --sample`: tablas que no se pudieron muestrear (sin permiso `SELECT`, tiempo agotado); sus columnas se clasificaron solo por el nombre |
| `from_dbml` | El catálogo se leyó de un DBML: qué no trae (motor, base, fecha de extracción), si el DBML cambió después de que Scavengr lo escribiera o qué tiene que el catálogo no representa (enums, relaciones muchos a muchos, acciones de las FK…) |

Los objetos que la base tiene y esta versión no extrae van en `unextracted`, cada uno con su tipo: `partitioned_table`, `foreign_table`, `empty_table`, `view`, `materialized_view`, `comment`, `function`, `procedure`, `trigger` u `other`.

## Leer un DBML

`sg.load(ruta)` lee un DBML al catálogo (por dentro, `read_dbml_file`; `read_dbml(texto)`, en `scavengr.infrastructure.parsers`, lee un texto).

El DBML que escribe `extract` termina con el catálogo de la extracción, comprimido, en unas líneas de comentario que empiezan por `// scavengr-catalog v1 sha256=` (`v1` es la versión del bloque; el catálogo de adentro dice la suya en `schema_version`). Si el DBML no cambió desde entonces (el hash lo comprueba), el catálogo sale de ahí: es exactamente el de la extracción, con lo que DBML no puede decir (la grafía de los tipos, los nombres de las llaves, los avisos, lo que va comentado), y se lee sin analizar el DBML. Contra el PostgreSQL del laboratorio:

```python
catalogo = sg.scan(env_file="pg.env")
sg.export(catalogo, "esquema.dbml")

leido = sg.load("esquema.dbml")
print(leido == catalogo, leido.source.engine, len(leido.tables))
```

```text
True postgresql 9
```

Si el DBML se editó, las tablas se leen del DBML y pierden lo que DBML no puede decir; el origen, los avisos y lo no extraído siguen saliendo del bloque, y un aviso `from_dbml` dice que el DBML cambió.

Un DBML sin el bloque (de dbdiagram, escrito a mano o generado por una versión anterior de Scavengr) se lee con pydbml. El motor sale de `database_type` (`PostgreSQL`, `MySQL`, `MariaDB`, `SQL Server`…); la base y la fecha de extracción van `null`, y lo que el catálogo no representa se avisa, nunca se descarta en silencio. Con este `tienda.dbml`:

```text
Project tienda {
  database_type: 'PostgreSQL'
}

Enum estado {
  nuevo
  pagado
}

Table clientes {
  id int [pk, increment]
  email varchar(255) [not null, unique]
}

Table pedidos {
  id int [pk]
  cliente_id int [ref: > clientes.id]
  estado estado [default: 'nuevo']
}
```

```python
externo = sg.load("tienda.dbml")
print(externo.source, externo.extracted_at)
for aviso in externo.warnings:
    print(aviso.code, aviso.message, aviso.objects)
```

```text
engine='postgresql' database=None server_version=None None
from_dbml El catálogo viene de un DBML sin el catálogo de Scavengr: no trae la base ni la fecha de extracción, que van como null. []
from_dbml El DBML tiene elementos que el catálogo no representa y no van en él: 1 enum (public.estado), 1 columna con increment (public.clientes.id). ['enum public.estado', 'public.clientes.id (increment)']
```

Un DBML sin esquema en el nombre de una tabla es de `public`, como en DBML: `clientes` es `public.clientes`. Así aparece también en `dictionary` y `report`, que leen el DBML a través del catálogo:

```text
$ scavengr dictionary -i tienda.dbml -o diccionario.xlsx
Aviso: El DBML tiene elementos que el catálogo no representa y no van en él: 1 enum (public.estado), 1 columna con increment (public.clientes.id).
Diccionario generado: diccionario.xlsx (5 entradas, EXCEL, 6,860 bytes)
```

Un DBML que pydbml rechaza lanza `InvalidDBML` con la línea, la columna y la sugerencia de revisarlo con `scavengr validate`.

## Validarlo desde otro programa

Cualquier validador de JSON Schema sirve. Con [jsonschema](https://pypi.org/project/jsonschema/) y el esquema descargado de la URL de arriba como `v2.json`:

```python
import json

import jsonschema

with open("catalogo.json", encoding="utf-8") as f:
    catalogo = json.load(f)
with open("v2.json", encoding="utf-8") as f:
    esquema = json.load(f)
jsonschema.validate(catalogo, esquema)
print("válido:", esquema["$id"])
```

```text
válido: https://scavengr.jsonrivera.dev/schemas/catalog/v2.json
```

## Versiones del contrato

`scavengr.catalog/v2` es extensible: acepta y conserva las claves que no conoce (salvo las de conexión, credenciales y valores de las filas), así que crece con campos opcionales y códigos nuevos en `warnings` y `unextracted` sin cambiar de versión, y un Scavengr de hoy lee el catálogo de uno posterior sin perder nada al reescribirlo. Renombrar, quitar o cambiar el tipo de un campo exige `scavengr.catalog/v3`. Un programa que lea el catálogo debería hacer lo mismo: ignorar o conservar los campos que no conoce y tratar un código desconocido como un aviso genérico.

`scavengr.catalog/v1` (la 0.5) era cerrado: su esquema rechaza cualquier clave que no conoce, así que un campo nuevo rompía a quien lo leía. Por eso la 0.6 escribe v2. Scavengr sigue leyendo v1: v2 lo contiene, y un catálogo v1 se lee tal cual y se escribe como v2. La 0.5 no lee v2: dice que el catálogo no cumple su contrato.
