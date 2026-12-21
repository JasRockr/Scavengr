# Catálogo (`scavengr.catalog/v1`)

El catálogo son los metadatos de una base en JSON: tablas, columnas, llaves, restricciones e índices, más lo que no se pudo ver o extraer. Es el formato que Scavengr usa por dentro y el que puede leer otro programa. Sus reglas no cambian sin cambiar de versión: un programa que entiende `scavengr.catalog/v1` sigue entendiendo cualquier catálogo v1.

El JSON Schema está publicado en <https://scavengr.jsonrivera.dev/schemas/catalog/v1.json>.

## Cómo obtenerlo

Hoy se obtiene desde Python: `extract` lo deja en `result.catalog`. La CLI todavía no lo escribe.

```python
from scavengr.application import ExtractMetadata
from scavengr.config.env_config import EnvConfigManager

config = EnvConfigManager("lector.env").get_db_config()
result = ExtractMetadata(config).execute("esquema.dbml")
catalogo = result.catalog

print(catalogo.schema_version, catalogo.source.engine, len(catalogo.tables))
for aviso in catalogo.warnings:
    print(aviso.code, aviso.objects)

with open("catalogo.json", "w", encoding="utf-8") as f:
    f.write(catalogo.to_json())
```

Contra el SQL Server del laboratorio, con un usuario sin el permiso `VIEW DEFINITION`:

```text
scavengr.catalog/v1 mssql 6
hidden_defaults ['dbo.clientes.saldo', 'ventas.pedidos.estado']
unextracted ['dbo.clientes']
```

Para leer un catálogo, `scavengr.catalog.parse_catalog(texto)` lo valida y devuelve el objeto; si no cumple el contrato, lanza `InvalidCatalog` con el campo que falla.

## Forma

Cada tabla se identifica por su esquema y su nombre, y lleva dentro sus columnas, su llave primaria, sus llaves foráneas, sus restricciones UNIQUE y sus índices. Un extracto real de la misma extracción (`ventas.pedidos`, con sus dos primeras columnas):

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
      "comment": null
    },
    {
      "name": "cliente_id",
      "position": 2,
      "type": "int",
      "nullable": false,
      "default": null,
      "comment": null
    }
  ],
  "primary_key": {
    "name": null,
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
  ]
}
```

Las reglas:

- Las claves van en inglés, porque es un formato para otros programas; los mensajes de los avisos van en español.
- Los campos vacíos se escriben como `null`: la forma del JSON es siempre la misma.
- Las columnas de una llave primaria, una llave foránea, una restricción UNIQUE o un índice van en el orden de la restricción. En una llave foránea, `columns` y `referred_columns` se emparejan por posición.
- El tipo de cada columna es el que da el motor, con longitud y precisión (`character varying(100)`, `decimal(12,2)`).
- Un elemento de un índice es una columna o una expresión (`lower(estado::text)`), nunca las dos. Las columnas `INCLUDE` van aparte, en `include`.
- `source` dice el motor, el nombre de la base y la versión del servidor. Nunca lleva host, puerto, usuario ni contraseña: un catálogo se comparte. Tampoco lleva valores de las filas.
- `extracted_at` es la fecha de la extracción en UTC. Si los metadatos salieron de la caché (`--cache`), es la de la extracción que se guardó.

Hoy el catálogo no trae el nombre de la llave primaria ni la versión del servidor, y las restricciones UNIQUE van como índices únicos: llegan cuando la extracción pase a SQLAlchemy.

## Avisos y objetos no extraídos

Lo que no se pudo ver va en `warnings`, con un código estable, el mensaje de la consola y los objetos afectados:

| `code` | Qué significa |
| --- | --- |
| `no_tables` | No se encontró ninguna tabla: la base está vacía o el usuario no tiene permiso para verlas |
| `no_primary_keys` | Ninguna tabla tiene llave primaria visible |
| `hidden_defaults` | Hay valores por defecto que el usuario no puede ver (en SQL Server, sin `VIEW DEFINITION`) |
| `limited_visibility` | Otro aviso de visibilidad del escáner, sin código propio |
| `unextracted` | La base tiene objetos que esta versión no extrae; van listados en `unextracted` |
| `fk_outside_catalog` | Una llave foránea apunta desde o hacia una tabla que no está en el catálogo |

Los objetos que la base tiene y esta versión no extrae van en `unextracted`, cada uno con su tipo: `partitioned_table`, `foreign_table`, `empty_table`, `view`, `materialized_view`, `comment`, `function`, `procedure`, `trigger` u `other`.

## Validarlo desde otro programa

Cualquier validador de JSON Schema sirve. Con [jsonschema](https://pypi.org/project/jsonschema/) y el esquema descargado de la URL de arriba como `v1.json`:

```python
import json

import jsonschema

with open("catalogo.json", encoding="utf-8") as f:
    catalogo = json.load(f)
with open("v1.json", encoding="utf-8") as f:
    esquema = json.load(f)
jsonschema.validate(catalogo, esquema)
print("válido:", esquema["$id"])
```

```text
válido: https://scavengr.jsonrivera.dev/schemas/catalog/v1.json
```

## Versiones del contrato

`scavengr.catalog/v1` admite campos opcionales nuevos y códigos nuevos en `warnings` y `unextracted`. Renombrar, quitar o cambiar el tipo de un campo exige `scavengr.catalog/v2`. Un programa que lea el catálogo debería ignorar los campos que no conoce y tratar un código desconocido como un aviso genérico.
