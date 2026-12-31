# Comandos

Opciones globales, antes del comando:

| Opción | Qué hace |
| --- | --- |
| `-v`, `--version` | Muestra la versión |
| `--verbose` | Muestra el detalle de cada paso, con fecha, nivel y módulo |
| `-h`, `--help` | Muestra la ayuda; `scavengr <comando> --help` la de cada comando |

## Rutas

Las rutas de `-i`, `-o` y `--env-file` aceptan variables de entorno y `~`, aunque la terminal no las expanda: PowerShell, por ejemplo, no expande `%USERPROFILE%` ni `~` en los argumentos de un programa. En Windows valen `%VAR%`, `$VAR` y `${VAR}`; en Linux y macOS, `$VAR` y `${VAR}`.

```text
scavengr extract -o "%USERPROFILE%\Desktop\esquema.dbml"
```

Si la ruta usa una variable que no está definida, el comando falla y no crea nada:

```text
Error: Archivo de salida (-o): la ruta usa %NO_EXISTE_SCV%, que no está definida: %NO_EXISTE_SCV%\x.dbml. Defínela o escribe la ruta completa.
```

## Salida y colores

Cada comando muestra lo que hace y un resumen al terminar. Los resultados van a la salida estándar; los avisos (`Aviso: …`) y los errores (`Error: …`) van a la salida de errores. El código de salida es 0 si el comando terminó bien y 1 si no.

Los colores se activan solos en una terminal y se apagan al redirigir la salida a un archivo o a otro programa. Para cambiarlo:

| Variable | Efecto |
| --- | --- |
| `NO_COLOR` | Con cualquier valor, sin colores. Gana a las otras dos |
| `SCAVENGR_FORCE_COLOR` | `1` fuerza los colores y `0` los apaga |
| `FORCE_COLOR` | Con cualquier valor, fuerza los colores |

En una terminal interactiva (con colores), la salida es más visual: los resúmenes salen en una tabla, los avisos y errores agrupados en un panel, el aviso de seguridad en un panel rojo, `extract` muestra el paso en curso mientras trabaja (y lo borra al terminar), y `validate` muestra las líneas del DBML alrededor de un error de sintaxis con la columna marcada. La ayuda (`--help`) también va con color. Si la consola no es UTF-8, los marcos son ASCII.

Sin terminal (al redirigir a un archivo, en un pipe, en CI o con `NO_COLOR`), la salida es la de los ejemplos de esta guía: una línea por mensaje, con `Aviso:` y `Error:`, para que la lean otros programas. `FORCE_COLOR` sin terminal colorea esas mismas líneas. Los datos son los mismos en los dos casos.

En Windows, la salida redirigida va en la página de códigos de la consola (cp850 en una consola en español), que es la que usa PowerShell para leer lo que escribe un programa: los acentos llegan bien con `2> errores.txt`, con un pipe (`scavengr info | Select-String …`) y con cualquier redirección en Windows PowerShell 5.1. Con `>` en PowerShell 7.4 o posterior y en `cmd`, el archivo guarda los bytes sin convertir, en esa misma página: `type` lo muestra bien, pero un editor que espera UTF-8 no. Para que todo salga en UTF-8, pon la consola en UTF-8 antes de ejecutar: `[Console]::OutputEncoding = [Text.Encoding]::UTF8` en PowerShell o `chcp 65001` en `cmd`. Si defines `PYTHONIOENCODING` o `PYTHONUTF8=1`, Scavengr usa esa codificación. Los archivos de texto que escribe con `-o` (DBML, CSV, JSON y reportes) van siempre en UTF-8.

=== "Windows (PowerShell)"

    ```powershell
    $env:NO_COLOR = "1"                    # para toda la sesión
    Remove-Item Env:NO_COLOR               # volver a los colores
    ```

=== "Windows (cmd)"

    ```bat
    set NO_COLOR=1
    set NO_COLOR=
    ```

=== "Linux / macOS"

    ```bash
    NO_COLOR=1 scavengr validate -i esquema.dbml   # solo para este comando
    export NO_COLOR=1                              # para toda la sesión
    ```

Con `--verbose`, además del resumen sale el detalle de cada paso por la salida de errores, con este formato:

```text
2026-12-22 19:53:25,302 DEBUG   scavengr.cli: Argumentos: {'verbose': True, 'command': 'validate', 'input': 'esquema.dbml'}
2026-12-22 19:53:25,562 INFO    scavengr.application.validate: Validando archivo: esquema.dbml
2026-12-22 19:53:25,692 INFO    scavengr.application.validate: Validación exitosa: 9 tablas, 4 relaciones
```

En una consola de Windows que no usa UTF-8, los caracteres que la consola no puede mostrar salen como `?` en lugar de detener el comando.

Los nombres y comentarios que muestra Scavengr vienen de la base o del DBML, y alguien más los puede haber escrito. Por eso los caracteres que manejan la terminal (los de control, como el que abre las secuencias que borran la pantalla o cambian el título, el retorno de carro que reescribe la línea y los que invierten la dirección del texto) se muestran escritos, nunca se envían tal cual:

```text
$ scavengr validate -i escape.dbml
Aviso: Tabla 'public.clientes\x1b[2J' no tiene primary key definida
DBML válido: escape.dbml (1 tabla, 0 relaciones)
1 advertencia encontrada (1 tabla sin PK)
```

## Archivos que lee

Scavengr lee un archivo hasta un límite y no lo abre si pesa más. Así, un archivo enorme o uno que no termina nunca no agota la memoria del equipo:

| Archivo | Límite | Para qué alcanza |
| --- | --- | --- |
| DBML (`validate`, `dictionary`, `report`) | 32 MiB | Unas 600 000 columnas |
| `.env` | 1 MiB | |
| Entrada de la caché | 64 MiB | Unas 500 000 columnas; una entrada mayor no se guarda y se avisa |

```text
$ scavengr validate -i enorme.dbml
Error: El DBML enorme.dbml pesa más de 32 MiB, el límite que Scavengr lee: no se abre para no agotar la memoria. Desde Python, read_dbml_file(ruta, max_bytes=...) acepta otro límite.
Error: DBML inválido: enorme.dbml (1 error)
```

La CLI no tiene una opción para cambiar los límites: un DBML de 32 MiB ya tiene cientos de miles de columnas, el diccionario se acerca al máximo de filas de Excel (1 048 576) y validarlo tarda minutos. Desde Python, `read_dbml_file(ruta, max_bytes=...)` acepta otro límite para el DBML, y los demás están en `scavengr.utils.input_limits`.

El catálogo incrustado al final de un DBML tampoco puede pedir más memoria que el propio DBML: se descomprime hasta 16 veces el tamaño del DBML más 1 MiB, y nunca más de 64 MiB. Un bloque que pasa de ahí, armado para agotar la memoria (una bomba de descompresión), no se lee: las tablas salen del DBML y se avisa.

## `init`

Crea el archivo `.env` con la plantilla de configuración, la misma que [`.env.example`](https://github.com/JasRockr/Scavengr/blob/main/.env.example): cada variable con lo que hace, las opcionales comentadas con su valor por defecto y, aparte, las variables de la consola que no van en un `.env`. Si ya existe, pregunta antes de sobrescribirlo.

| Opción | Qué hace |
| --- | --- |
| `--global` | Lo crea en `~/.scavengr.env` en vez del directorio actual |

```text
$ scavengr init
Configuración local creada: C:\proyectos\mi-bd\.env

Próximos pasos:
   1. Edita el archivo .env de esta carpeta
   2. Completa la conexión: DB_TYPE, DB_HOST, DB_NAME, DB_USER y DB_PASSWORD
   3. Ejecuta: scavengr extract -o esquema.dbml
```

Si el archivo ya existe, pregunta `¿Sobrescribir? (y/N)`; con cualquier respuesta que no sea `y` o `s`, lo deja como está y termina con código 0.

## `extract`

Lee tablas, columnas, tipos, PK, FK e índices de la base configurada y escribe un archivo DBML que se puede abrir en [dbdiagram.io](https://dbdiagram.io).

| Opción | Qué hace |
| --- | --- |
| `-o`, `--output` | Archivo de salida: el DBML o, si termina en `.json`, el catálogo `scavengr.catalog/v2` en JSON. Sin esta opción usa `<OUTPUT_FILE_PREFIX>_extracted.dbml` |
| `--env-file` | Archivo `.env` que quieres usar; con él no se leen los otros `.env` (ver [Configuración](configuration.md#que-archivo-gana)) |
| `--cache` | Guarda los metadatos en la caché del usuario y los reutiliza durante 24 horas (ver [`cache`](#cache)) |
| `--force-refresh` | Con `--cache`, descarta lo guardado y vuelve a leer la base |
| `--rules ARCHIVO` | Reglas de clasificación propias para la clasificación del catálogo; se puede repetir y reemplaza a `SCAVENGR_RULES` (ver [Reglas de clasificación](rules.md)) |
| `--sample` | Muestrea valores para afinar la sensibilidad: lee hasta 1000 filas por tabla con `SELECT` y guarda solo conteos de patrones, nunca valores (ver [Muestreo de valores](#muestreo-de-valores)). Apagado por defecto |
| `--sample-rows N` | Con `--sample`, filas por tabla: de 1 a 10 000 (por defecto, 1000 o `SCAVENGR_SAMPLE_ROWS`) |
| `--sample-timeout SEGUNDOS` | Con `--sample`, tiempo límite de cada consulta: de 0.1 a 60 (por defecto, 5 o `SCAVENGR_SAMPLE_TIMEOUT`) |

```bash
scavengr extract -o esquema.dbml
scavengr extract -o esquema.json
scavengr extract --env-file prod.env -o esquema-prod.dbml
scavengr extract --cache -o esquema.dbml
scavengr extract --cache --force-refresh -o esquema.dbml
```

Salida:

```text
$ scavengr extract --env-file pg.env -o esquema.dbml
Configuración cargada desde: pg.env
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
DBML generado: esquema.dbml (9 tablas, 38 columnas, 4 relaciones, 4,861 bytes)
```

Con `-o esquema.json` escribe el catálogo, con todo lo que se extrajo; `dictionary`, `report` y `validate` lo leen igual que el DBML (ver [Catálogo](catalog.md#usarlo-en-los-demas-comandos)):

```text
$ scavengr extract --env-file pg.env -o esquema.json
Configuración cargada desde: pg.env
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
Catálogo generado: esquema.json (9 tablas, 38 columnas, 4 relaciones, 15,896 bytes)
```

Con `--cache`, si los metadatos salen de la caché, el resumen termina en `desde la caché` y no hay conexión a la base.

Si el usuario no puede ver parte de la base, `extract` igual genera el DBML, pero lo avisa antes del resumen en lugar de terminar en un éxito silencioso. Por ejemplo, en SQL Server con un usuario sin el permiso `VIEW DEFINITION`:

```text
$ scavengr extract --env-file lector.env -o esquema.dbml
Configuración cargada desde: lector.env
Base de datos: mssql en localhost:14333
Aviso: No se ven los valores por defecto de 2 columnas (dbo.clientes.saldo, ventas.pedidos.estado): falta el permiso VIEW DEFINITION. Esos default no se extraen.
DBML generado: esquema.dbml (6 tablas, 21 columnas, 4 relaciones, 4,059 bytes)
```

También avisa si no ve ninguna tabla o si ninguna tabla tiene llave primaria visible. Estos avisos van también comentados al inicio del DBML, para que quien reciba el archivo sin ver la consola sepa que puede estar incompleto:

```text
// Avisos de visibilidad: este DBML puede estar incompleto.
//   No se ven los valores por defecto de 2 columnas (dbo.clientes.saldo, ventas.pedidos.estado): falta el permiso VIEW DEFINITION. Esos default no se extraen.
```

Nada se descarta en silencio. Lo que la base tiene y DBML no puede representar va en el DBML como comentario o como nota, y `extract` lo avisa:

- una FK de una columna hacia sí misma (la base la acepta, DBML no), o desde o hacia una tabla que no está en la extracción: va comentada al final del DBML;
- una PK, un índice, una restricción UNIQUE o una FK sobre columnas que el usuario no ve, y una tabla sin columnas visibles: van comentados al final;
- una nota que termina en barra invertida (DBML la tomaría como escape de la comilla de cierre): va con un espacio después;
- un valor por defecto con comilla invertida: va como comentario en su columna;
- un nombre con comillas dobles: DBML no las admite, así que va con comilla simple y el nombre original en la nota de la columna o tabla;
- un tipo de índice que DBML no admite (`gin`, `clustered`…) y la expresión original de un índice funcional de MySQL 8 van en la nota del índice (estos dos no generan aviso: quedan en el DBML).

DBML no tiene vistas ni tablas particionadas: van como tablas, con una nota que dice qué son (`Vista en la base`, `Tabla particionada`, `Partición de public.eventos`). Los comentarios de tablas y columnas van como notas. Así queda en el laboratorio de PostgreSQL:

```text
Table public.clientes {
  id integer [pk, not null, default: `nextval('clientes_id_seq'::regclass)`]
  ...
  email varchar(255) [not null, note: 'Correo de contacto']
  ...

  Note: 'Maestro de clientes'
}

Table public.eventos {
  id bigint
  fecha date
  payload jsonb

  Note: 'Tabla particionada'
}

Table ventas.v_resumen {
  cliente_id integer
  t float8

  Note: 'Vista en la base'
}
```

`validate` no pide llave primaria a una tabla cuya nota empieza por `Vista en la base`. Lo que esta versión todavía no extrae (tablas foráneas, vistas materializadas, tablas sin columnas, funciones, procedimientos y triggers) se lista al inicio del DBML, en `// Objetos de la base que esta versión no extrae:`, y se avisa con su recuento.

Al final del DBML va el catálogo de la extracción, comprimido, en unas líneas de comentario. Con él, Scavengr vuelve a leer el DBML sin perder lo que DBML no puede decir: la grafía de los tipos, los nombres de las llaves, los avisos y lo que va comentado (ver [Leer un DBML](catalog.md#leer-un-dbml)). Un hash de lo anterior detecta si el DBML se editó; en ese caso Scavengr lee las tablas del DBML y lo avisa. dbdiagram y los demás programas que leen DBML lo ignoran, porque es un comentario. Lleva lo mismo que el catálogo: nunca host, puerto, usuario ni contraseña. Por eso el archivo pesa más: en el laboratorio de PostgreSQL pasa de 2,058 a 4,861 bytes. Así termina (los datos, recortados):

```text
// scavengr-catalog v1 sha256=5da4f028eb5e1977603a59e9819c640a8796b696401cce8c8e2906dc7dcc1f2e
// Catálogo scavengr.catalog/v2 de este DBML, comprimido. Scavengr lo lee
// sin pérdida mientras el DBML no cambie; si se edita, lee las tablas del
// DBML y lo avisa.
// eNrtW81y2zYQfhUOL5FnJFWULcXWLXXamXTStJPk1E6GA4ErGQkI0CApR/X4Efognb5Bc0terAvw
// ...
```

### Seguridad de la conexión

Scavengr solo ejecuta consultas de lectura sobre el catálogo y no modifica datos. En PostgreSQL y MySQL/MariaDB, además, abre la sesión en modo de solo lectura, así que una escritura fallaría aunque el usuario tuviera permisos; `extract` lo confirma con una línea:

```text
$ scavengr extract --env-file pg.env -o esquema.dbml
Configuración cargada desde: pg.env
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
DBML generado: esquema.dbml (9 tablas, 38 columnas, 4 relaciones, 4,861 bytes)
```

SQL Server no permite abrir la sesión en solo lectura. Si el usuario puede escribir, `extract` termina con un aviso de seguridad en un recuadro, al final de la salida para que no se pierda:

```text
$ scavengr extract --env-file sa.env -o esquema.dbml
Configuración cargada desde: sa.env
Base de datos: mssql en localhost:14333
DBML generado: esquema.dbml (6 tablas, 21 columnas, 4 relaciones, 3,728 bytes)
+==============================================================================+
| AVISO DE SEGURIDAD                                                           |
|                                                                              |
| El usuario de la conexión puede escribir en la base (INSERT, UPDATE, DELETE, |
| ALTER, CREATE TABLE). Scavengr solo ejecuta consultas de lectura sobre el    |
| catálogo y no modifica datos, pero SQL Server no permite abrir la sesión en  |
| modo de solo lectura. Usa un usuario de solo lectura (db_datareader).        |
+==============================================================================+
```

El mismo recuadro aparece si un servidor PostgreSQL o MySQL no acepta el modo de solo lectura. Con `--cache`, si los metadatos salen de la caché no hay conexión, así que no se muestra ninguno de los dos mensajes. Si la contraseña es de prueba (`root`, `admin`, `password`, `123456` o vacía), sale un aviso antes de conectar.

| Mensaje | Qué pasó |
| --- | --- |
| `Error: No existe el archivo de configuración: prod.env` | La ruta de `--env-file` está mal. No se busca otro archivo |
| `Error: La variable de entorno requerida 'DB_TYPE' no está configurada.` | No hay configuración: ni `.env` ni variables del proceso. Usa `scavengr init` o `--env-file` |
| `Error: Valor inválido para DB_PORT: '54x3'. Debe ser un número.` | `DB_PORT` no es un número |
| `Error: No se pudo conectar a PostgreSQL: …` | El servidor no responde en ese host y puerto, o rechazó el usuario. El resto del mensaje es el del driver |

La caché guarda en JSON solo la estructura de la base (tablas, columnas, restricciones e índices), nunca valores de las filas ni contraseñas. Hay una entrada por tipo de base, host, puerto, base y usuario, así que el administrador y un usuario de solo lectura no comparten caché. Cada entrada vence a las 24 horas, y las vencidas se borran solas al guardar otra. Dónde vive y cómo vaciarla está en [`cache`](#cache).

### Muestreo de valores

Sin `--sample`, Scavengr no lee ninguna fila: la sensibilidad sale de los nombres. Con `--sample` lee hasta 1000 filas de cada tabla y cuenta cuántos valores de cada columna tienen la forma de un dato sensible. Lo que ve puede subir el nivel de una columna aunque su nombre no diga nada, y sube o baja la confianza.

| Patrón | Qué comprueba | Efecto |
| --- | --- | --- |
| `luhn` | 13 a 19 dígitos que pasan el algoritmo de Luhn, como un número de tarjeta | Si lo pasa al menos el 80 % de los valores no nulos (y al menos 5), la columna sube a dato de tarjeta de pago (CRÍTICO). Si el nombre dice tarjeta y casi nada lo pasa, baja la confianza |
| `nit` | NIT colombiano con su dígito de verificación (`900123456-8`) | Igual: sube a dato personal |
| `email` | `usuario@dominio.tld` | Igual: sube a dato personal, salvo en una tabla que no describe personas |
| `cedula` | 6 a 10 dígitos, la forma de una cédula | Solo confirma un nombre que ya sugiere un dato personal: muchos números tienen esa forma |
| `phone` | 7 a 15 dígitos con `+`, espacios, guiones o paréntesis | Igual que `cedula` |

La evidencia nunca baja el nivel: eso lo decide solo el nombre.

Con datos sintéticos en el PostgreSQL del laboratorio (una tabla con números de tarjeta en una columna llamada `c1`, y otra sin permiso `SELECT` para el usuario de solo lectura):

```text
$ scavengr extract --env-file pg.env -o esquema.json --sample
Configuración cargada desde: pg.env
Base de datos: postgresql en localhost:5433
Muestreo: hasta 1000 filas por tabla, 5 s por consulta. Necesita permiso SELECT sobre las tablas y guarda solo conteos de patrones, nunca valores.
Sesión de solo lectura: Scavengr no puede modificar la base.
Aviso: No se pudo muestrear 1 tabla (sin permiso SELECT: muestreo_prueba.secreta). Sus columnas se clasificaron solo por el nombre; el muestreo necesita permiso SELECT sobre las tablas.
Catálogo generado: esquema.json (11 tablas, 43 columnas, 4 relaciones, 22,199 bytes)
```

La columna `c1` queda así en el catálogo: solo conteos, ningún valor.

```json
{
  "level": "CRÍTICO",
  "category": "pago",
  "confidence": 0.9,
  "explanation": "Muestreo: 6 de 6 valores no nulos pasan Luhn (forma de número de tarjeta). Ningún término de las reglas coincide con el nombre.",
  "sources": ["pci-req3", "pci-3-3-1-2", "pci-3-4-1", "pci-3-5-1"],
  "package": "pci",
  "term": null,
  "evidence": {"sampled_rows": 6, "non_null": 6, "pattern_matches": {"luhn": 6}}
}
```

Lo que el muestreo cuida:

- **Ningún valor sale de la memoria.** Cada valor se cuenta y se descarta: no va a los logs (ni con `--verbose`), a la caché, al catálogo, al DBML, al diccionario ni al informe. Si una consulta falla, el mensaje del motor tampoco se copia, porque podría traer un valor: solo se dice por qué (sin permiso `SELECT`, tiempo agotado u otro error).
- **Límites.** Como mucho 10 000 filas por tabla y 60 s por consulta (`--sample-rows`, `--sample-timeout`). Cada valor se recorta a 256 caracteres en la propia consulta. Las columnas binarias, de fecha, booleanas, JSON y XML no se leen.
- **Consultas.** Las arma SQLAlchemy con los nombres citados, sin SQL armado a mano, y van en la misma sesión de solo lectura que la extracción (PostgreSQL y MySQL/MariaDB). El tiempo límite es el del motor: `statement_timeout` en PostgreSQL, `max_statement_time` en MariaDB, `MAX_EXECUTION_TIME` en MySQL y el tiempo de espera de la consulta en SQL Server.
- **Permisos.** El muestreo necesita `SELECT` sobre las tablas, más que la extracción. Una tabla que el usuario no puede leer se avisa (`sample_incomplete` en el catálogo) y sus columnas se clasifican por el nombre.
- **Caché.** Con `--cache`, los metadatos pueden salir de la caché, pero el muestreo siempre se conecta: la caché nunca guarda nada de las filas.

Muestrear es leer datos personales, y eso también es un tratamiento: úsalo solo con la autorización del responsable de la base.

## `cache`

Muestra o borra la caché que crea `extract --cache`.

| Acción | Qué hace |
| --- | --- |
| `info` | Dónde está la caché, cuánto ocupa y una línea por entrada: base, usuario, antigüedad y si sigue vigente |
| `clear` | Borra todas las entradas. Pide confirmación; `--yes` (o `-y`) la omite, para scripts |
| `clear --expired` | Borra solo las entradas vencidas, sin preguntar |

```text
$ scavengr cache info
Caché: C:\Users\ana\AppData\Local\Scavengr\Cache
3 entradas, 18.5 KB
  mssql localhost:14333/scv (sa)  hace 1 min  vigente  5.2 KB
  postgresql localhost:5433/scv (lector)  hace 1 min  vigente  7.8 KB
  mssql localhost:14333/scv (lector)  hace 1 min  vigente  5.5 KB

$ scavengr cache clear
¿Borrar 3 entradas (18.5 KB) de la caché? (y/N): y
Se borraron 3 entradas de la caché.
```

La caché vive en la carpeta de caché del usuario:

| Sistema | Carpeta |
| --- | --- |
| Windows | `%LOCALAPPDATA%\Scavengr\Cache` |
| Linux | `$XDG_CACHE_HOME/scavengr`, o `~/.cache/scavengr` |
| macOS | `~/Library/Caches/Scavengr` |

La variable `SCAVENGR_CACHE_DIR` la cambia. En Linux y macOS, la carpeta y los archivos solo los puede leer tu usuario. `clear` solo borra archivos de la caché: si en esa carpeta hay otro archivo, no lo toca.

Las versiones anteriores guardaban la caché en `.scavengr_cache/`, dentro del directorio de trabajo. Si ejecutas `cache info` o `cache clear` en un directorio que la tiene, también la muestran y la borran.

## `validate`

Revisa un archivo DBML o un catálogo JSON.

| Opción | Qué hace |
| --- | --- |
| `-i`, `--input` | Archivo DBML o catálogo JSON (`.json`) |

Revisa el archivo con la gramática completa de DBML ([pydbml](https://pypi.org/project/pydbml/)): si hay un error de sintaxis, da su línea y su columna. Después informa todos los problemas de una vez, no solo el primero. Son errores, porque el parser oficial de DBML (`@dbml/core`) también los rechaza:

- una tabla repetida, una tabla sin columnas o una columna repetida;
- un índice sin columnas o con una columna que la tabla no tiene (las expresiones no se revisan);
- una relación hacia una tabla o una columna que no existen, o de una columna hacia sí misma.

Las tablas se identifican por `schema.tabla`; un nombre sin esquema es de `public`, como en DBML. `validate` coincide con `@dbml/core` en un corpus de archivos válidos e inválidos que se prueba en cada cambio.

Son advertencias, porque el archivo sigue siendo DBML válido: el esquema vacío y las tablas sin PK.

Con `-i esquema.json` revisa el catálogo contra el contrato `scavengr.catalog/v2` (o `v1`, el de la 0.5): un JSON que no lo cumple es un error, con el campo que falla. Advierte las tablas sin PK, como con el DBML, y lo que el catálogo no vio; el resumen dice `Catálogo válido`. Hay un ejemplo en [Catálogo](catalog.md#usarlo-en-los-demas-comandos).

La revisión de la gramática tarda alrededor de un segundo por cada 40 tablas de 30 columnas.

Salida con advertencias (código 0):

```text
$ scavengr validate -i esquema.dbml
Aviso: Tabla 'public.eventos' no tiene primary key definida
Aviso: Tabla 'public.eventos_2026' no tiene primary key definida
Aviso: Tabla 'ventas.items_hist' no tiene primary key definida
DBML válido: esquema.dbml (9 tablas, 4 relaciones)
3 advertencias encontradas (3 tablas sin PK)
```

Salida con errores (código 1):

```text
$ scavengr validate -i roto.dbml
Error: El índice 'PK__clientes__40F9A207B2878AD1' de la tabla 'dbo.clientes' usa la columna 'codigo', que la tabla no tiene
Error: El índice 'PK__clientes__3213E83FB01ACDE3' de la tabla 'rrhh.clientes' usa la columna 'id', que la tabla no tiene
Error: El índice 'UQ__clientes__AB6E616485BC283F' de la tabla 'rrhh.clientes' usa la columna 'email', que la tabla no tiene
Error: DBML inválido: roto.dbml (3 errores)
```

`roto.dbml` es un DBML que generaba la 0.0.4 contra SQL Server. Un error de sintaxis sale con su línea y su columna; con este `sintaxis.dbml`, al que le falta el `]` de la línea 2:

```text
Table ventas.pedidos {
  id int [pk
  estado varchar(20)
}
```

```text
$ scavengr validate -i sintaxis.dbml
Error: Línea 3, columna 3: Sintaxis DBML inválida: Expected ']', found 'estado'
Error: DBML inválido: sintaxis.dbml (1 error)
```

## `dictionary`

Genera el diccionario de datos: una fila por columna.

| Opción | Qué hace |
| --- | --- |
| `-i`, `--input` | Archivo DBML o catálogo JSON (`.json`) |
| `-o`, `--output` | Archivo de salida |
| `-f`, `--format` | `excel`, `csv` o `json`. Sin esta opción sale de la extensión: `.xlsx`, `.csv` o `.json` |
| `--rules ARCHIVO` | Reglas de clasificación propias; se puede repetir y reemplaza a `SCAVENGR_RULES` (ver [Reglas de clasificación](rules.md)) |

```bash
scavengr dictionary -i esquema.dbml -o diccionario.xlsx
scavengr dictionary -i esquema.dbml -o diccionario.csv
scavengr dictionary -i esquema.dbml -o salida.txt -f json
```

Salida:

```text
$ scavengr dictionary -i esquema.dbml -o diccionario.xlsx
Diccionario generado: diccionario.xlsx (38 entradas, EXCEL, 11,186 bytes)
```

Si un campo no se puede calcular para alguna columna (la máscara, los criterios de calidad o el tipo de relación), el diccionario se genera igual con ese campo vacío, pero `dictionary` lo avisa antes del resumen, un aviso por campo y error, con las columnas afectadas (hasta 10):

```text
Aviso: No se pudo calcular <campo> de <N> columnas (<tabla.columna>, …): <error>. Ese campo quedó vacío en el diccionario.
```

En una ejecución normal no ocurre: el aviso existe para que un fallo de los servicios que calculan esos campos nunca deje el diccionario incompleto en silencio.

Si `-o` apunta a una carpeta donde no se puede escribir, falla antes de leer el DBML: `Error: No se puede escribir en …`. Con una extensión que no es `.xlsx`, `.csv` ni `.json` también falla sin escribir nada; `.xls` no se acepta porque el archivo que se genera es `.xlsx`:

```text
$ scavengr dictionary -i esquema.dbml -o diccionario.xls
Error: Formato no soportado: .xls. Formatos válidos: csv (.csv), excel (.xlsx), json (.json)
```

`-i` acepta también el catálogo JSON de `extract -o esquema.json`; el diccionario sale igual que desde el DBML. `dictionary` y `report` leen el DBML a través del catálogo: si el DBML trae lo que el catálogo no representa (enums, TableGroups, notas libres, relaciones muchos a muchos, acciones de las FK…), lo avisan con su nombre:

```text
$ scavengr dictionary -i con-enum.dbml -o diccionario.xlsx
Aviso: El DBML tiene elementos que el catálogo no representa y no van en él: 1 enum (ventas.estado_pedido).
Diccionario generado: diccionario.xlsx (38 entradas, EXCEL, 11,229 bytes)
```

También repiten lo que el usuario no pudo ver al extraer (en SQL Server sin `VIEW DEFINITION`, los valores por defecto), porque el diccionario sale sin eso. El detalle está en [Catálogo](catalog.md#usarlo-en-los-demas-comandos).

El CSV va en UTF-8 con BOM, que es lo que Excel necesita para mostrar bien los acentos. El JSON va en UTF-8 sin BOM, como pide el estándar; cualquier programa lo lee sin pasos extra.

Una hoja de cálculo ejecuta como fórmula el texto que empieza con `=`, y en un CSV también el que empieza con `+`, `-`, `@`, tabulador o retorno. Un nombre o un comentario como `=HYPERLINK(…)`, escrito en la base o en el DBML por alguien más, terminaría activo en el archivo de quien lo abre. Por eso, en Excel esas celdas van como texto (se ven igual, pero no se ejecutan) y en CSV llevan un apóstrofo delante, como recomienda OWASP. `dictionary` lo avisa con las columnas afectadas; el JSON no cambia. Con una tabla llamada `=2+5`:

```text
$ scavengr dictionary -i peligro.dbml -o diccionario.xlsx
Aviso: 2 celdas empiezan con «=» y van como texto, no como fórmula, para que Excel no las ejecute (columnas MODULO).
Diccionario generado: diccionario.xlsx (2 entradas, EXCEL, 6,092 bytes)
$ scavengr dictionary -i peligro.dbml -o diccionario.csv
Aviso: 4 celdas empiezan con =, +, -, @, tabulador o retorno: van con un apóstrofo delante para que una hoja de cálculo no las ejecute como fórmula (columnas MODULO, MASCARA, EJEMPLOS_VALIDOS).
Diccionario generado: diccionario.csv (2 entradas, CSV, 1,300 bytes)
```

La máscara de un teléfono (`+XX XXX XXX XXXX`) también empieza con `+`: en el CSV va como `'+XX XXX XXX XXXX`. Sin el apóstrofo, Excel intentaría calcularla como fórmula. En el laboratorio de PostgreSQL:

```text
$ scavengr dictionary -i esquema.dbml -o diccionario.csv
Aviso: 2 celdas empiezan con =, +, -, @, tabulador o retorno: van con un apóstrofo delante para que una hoja de cálculo no las ejecute como fórmula (columnas MASCARA, EJEMPLOS_VALIDOS).
Diccionario generado: diccionario.csv (38 entradas, CSV, 19,988 bytes)
```

Los caracteres de control que Excel no admite (un `\x07` en el nombre de una tabla, por ejemplo) ya no hacen fallar la exportación: van escritos como `\x07`, y se avisa.

Los 21 campos de cada fila:

| Campo | Contenido |
| --- | --- |
| `TABLA`, `NOMBRE_DATO` | Tabla (con esquema) y columna |
| `TIPO_DE_DATO`, `LONGITUD` | Tipo y longitud o precisión |
| `DESCRIPCION` | Descripción generada a partir del nombre |
| `REGEX`, `MASCARA` | Patrón de validación sugerido y máscara de formato: cómo luce el dato (`AAAA-MM-DD`, `usuario@dominio.com`), no un valor real |
| `CRITERIOS_CALIDAD` | Reglas de calidad sugeridas |
| `TABLA_MAESTRA`, `CAMPO_MAESTRO`, `TIPO_RELACION` | A qué tabla y columna apunta, si es FK |
| `ES_MAESTRA`, `ES_PK`, `ES_NULLABLE` | Si la tabla es maestra, si la columna es PK y si acepta nulos |
| `EJEMPLOS_VALIDOS` | Valores de ejemplo inventados, no leídos de la base |
| `FUENTE_CAPTURA`, `MODULO` | Sistema de origen y módulo funcional estimado |
| `SENSIBILIDAD` | `BAJO`, `MEDIO`, `ALTO` o `CRÍTICO` |
| `CONFIANZA` | `alta`, `media` o `baja`: qué tan directa fue la evidencia. Baja es un nombre que no se entiende y conviene revisar |
| `EXPLICACION_SENSIBILIDAD` | Por qué: qué término coincidió y de qué paquete de reglas, qué se interpretó (una abreviatura, un plural, palabras juntas) y qué contexto anuló una coincidencia |
| `OBSERVACIONES` | Advertencias y recomendaciones; el comentario de la columna; el valor por defecto, tal como lo da el motor; los índices que incluyen la columna (por nombre, por una expresión que la nombra o en su `INCLUDE`), y el comentario de la tabla |

Por ejemplo, `OBSERVACIONES` de dos columnas del laboratorio de PostgreSQL: `public.clientes.email`, con un índice único y el comentario de su tabla, y `ventas.pedidos.estado`, con un valor por defecto y un índice por expresión que la nombra:

```text
⚠️ Email obligatorio puede causar problemas de registro | 📊 Alta cardinalidad esperada - Distribución uniforme - B-Tree index recomendado | 📝 Correo de contacto | 🗂 Índice único clientes_email_key (email) | 📋 Tabla: Maestro de clientes
💡 Definir ENUM o CHECK constraint para valores válidos | 💡 Documentar estados posibles y transiciones válidas | ⚡ Baja cardinalidad: índice bitmap (Oracle) o parcial (PostgreSQL) puede ser eficiente | 📊 Baja cardinalidad - Pocos valores únicos - Considerar índice bitmap/parcial | 🔧 Default: 'nuevo'::character varying | 🗂 Índice idx_ped_lower (lower(estado::text))
```

El valor por defecto va como lo da el motor: en SQL Server, `((0))`, con los paréntesis que agrega el motor. Solo el DBML lo limpia (`(0)`), porque no admite esos paréntesis.

La sensibilidad se decide por el nombre de la columna y el de su tabla; Scavengr no lee los datos. Separa el nombre en palabras (`NumeroDocumento`, `numero_documento` y `numeroDocumento` dan lo mismo), ignora las tildes y los conectores (`fecha_de_nacimiento`), expande abreviaturas (`nro_doc`), lee los plurales en singular, separa palabras juntas (`fechanacimiento`) y descarta el prefijo de la tabla (`cli_nombre` en `clientes`). Si dos términos se solapan, manda el más largo (`palabra_clave` no es una credencial). Descarta una coincidencia si el contexto dice que no es de una persona: una palabra de la columna (`genero_producto`, `ips_count`) o una tabla que no describe personas (`nombre` en `productos` o `telefono` en `sucursales`); una credencial, en cambio, lo es en cualquier tabla. Cada categoría cita su norma; el detalle, con el texto literal y la huella de cada documento consultado, está en [Fuentes legales](../legal/fuentes.md). Es una sugerencia: no reemplaza la revisión del responsable del tratamiento. La clasificación se decide por los nombres, sin leer los datos, con un vocabulario fijo que trae Scavengr (paquetes de reglas en YAML): un nombre que el vocabulario no reconoce queda en BAJO. Puedes sumar reglas propias con `--rules` (ver [Reglas de clasificación](rules.md)). El muestreo opcional de valores llega en la 0.6.0, con la Fase 2 (C5).

## `report`

Genera un informe de calidad del esquema.

| Opción | Qué hace |
| --- | --- |
| `-i`, `--input` | Archivo DBML o catálogo JSON (`.json`) |
| `-o`, `--output` | Archivo de salida: `.xlsx` para Excel o `.json`. Con otra extensión, el comando falla sin escribir nada |
| `--rules ARCHIVO` | Reglas de clasificación propias; se puede repetir y reemplaza a `SCAVENGR_RULES` (ver [Reglas de clasificación](rules.md)) |

```bash
scavengr report -i esquema.dbml -o informe.xlsx
scavengr report -i esquema.dbml -o informe.json
```

Salida:

```text
$ scavengr report -i esquema.dbml -o informe.xlsx
Informe generado: informe.xlsx (XLSX, 9 tablas, 38 columnas, calidad 46.22%)
```

Contenido:

- **Resumen General:** tablas, columnas, relaciones, PK, FK, nulos.
- **Calidad de Datos:** puntuación general y por dimensión (completitud, integridad referencial, consistencia de nombres y documentación).
- **Tipos de Datos:** los tipos más usados y su distribución por categoría.
- **Seguridad:** la distribución de la sensibilidad y de la confianza, y dos tablas: las columnas sensibles (MEDIO o más) con su nivel, su confianza y su explicación, y las que conviene revisar a mano, en BAJO con confianza baja porque su nombre no se entiende.
- **Recomendaciones.**
- **Estructura:** el tipo de cada tabla (tabla, vista, tabla particionada, partición), su comentario y sus índices, incluidas las restricciones UNIQUE, con sus elementos (columnas o expresiones) y sus columnas `INCLUDE`. Lo que el diccionario, una fila por columna, no muestra entero.

En Excel, cada punto es una hoja. Como en `dictionary`, ninguna celda que venga de la base o del DBML se guarda como fórmula, y se avisa con las hojas afectadas. El JSON trae además el análisis de relaciones y de normalización, y la estructura va en `analisis.estructura`. La seguridad va en `analisis.seguridad_sensibilidad`; en el laboratorio de PostgreSQL, 14 columnas sensibles (la primera, abajo) y una por revisar, la columna `t` de la vista `ventas.v_resumen`:

```json
"distribucion_confianza": {"alta": 19, "media": 18, "baja": 1},
"columnas_sensibles": [
  {
    "tabla": "public.clientes",
    "columna": "nombre",
    "nivel": "ALTO",
    "confianza": "alta",
    "confianza_valor": 0.99,
    "explicacion": "Coincide con «nombre» (Dato personal (Ley 1581 de 2012, art. 3, lit. c), paquete co-ley1581)."
  },
  …
],
"revisar": [
  {
    "tabla": "ventas.v_resumen",
    "columna": "t",
    "nivel": "BAJO",
    "confianza": "baja",
    "confianza_valor": 0.4,
    "explicacion": "Ningún término de las reglas coincide con el nombre."
  }
]
```

No hay salida CSV:

```text
$ scavengr report -i esquema.dbml -o informe.csv
Error: Formato no soportado: .csv. Formatos válidos: .xlsx, .json
```

## `info`

Muestra el entorno de Scavengr, útil para revisar una instalación o adjuntarlo a un reporte. No tiene opciones.

```bash
scavengr info
```

| Dato | Contenido |
| --- | --- |
| Primera línea | Versión de Scavengr |
| `Python`, `Sistema` | Versión e implementación de Python, y sistema operativo |
| `Entorno` | Si corre dentro de un venv, y cuál |
| `Paquete` | De qué carpeta se carga Scavengr (en otra carpeta que la del entorno: código fuente o instalación editable) |
| `Dependencias` | `completas`, o cuáles faltan y cómo reinstalarlas |
| `Comando scavengr` | Qué ejecuta el comando `scavengr` de tu `PATH`, y si es otra instalación |
| `PostgreSQL`, `MySQL/MariaDB`, `SQL Server` | El driver instalado y su versión, o la orden que lo instala: `pip install "scavengr[postgres]"`, o, si Scavengr se instaló con pipx o uv, la de ese gestor con los extras que ya tienes (`pipx install --force "scavengr[postgres,mysql]"`). Si el paquete está pero no carga porque le falta una biblioteca del sistema (pyodbc sin unixODBC en Linux), dice `instalado, pero no carga` con el motivo, no `no instalado`. En SQL Server, además, los drivers ODBC disponibles |
| `Configuración` | Qué archivos `.env` se cargarían, en orden. Nunca muestra su contenido |
| `Caché` | Carpeta de la caché (ver [`cache`](#cache)) |
| `Documentación`, `Fuentes legales`, `Repositorio` | Enlaces |
| `Licencia` | La licencia del paquete instalado |

En una terminal interactiva muestra además el nombre de Scavengr en ASCII art y los datos en una tabla; sin terminal, una línea `Dato: valor` por dato.

Después avisa de lo que puede causar confusión, sin tocar nada:

- otras instalaciones de Scavengr en el `PATH`, con su versión (y si son editables, desde qué carpeta) y el comando exacto para desinstalarlas;
- si el comando `scavengr` de tu `PATH` ejecuta otra instalación que no es la que estás usando;
- una caché de versiones anteriores (`.scavengr_cache/`) en la carpeta actual.

Las versiones se leen de los metadatos que pip deja junto a cada instalación, sin ejecutarlas. Ten en cuenta que estos avisos los da una versión nueva: si el `scavengr` de tu `PATH` es una versión antigua, se ejecuta esa, que no sabe hacer esta revisión. En ese caso usa `python -m scavengr info` con el Python donde instalaste la versión nueva.

Si falta una dependencia obligatoria (por ejemplo, al ejecutar el código del repositorio con un Python que no las tiene), la CLI no se cae: usa la salida en texto plano e `info` dice cuáles faltan.

## Flujo completo

La guía [Primeros pasos](quickstart.md) recorre este flujo con la salida de cada paso y cómo ejecutarlo en cada sistema.

```bash
scavengr init
scavengr extract -o esquema.dbml
scavengr validate -i esquema.dbml
scavengr dictionary -i esquema.dbml -o diccionario.xlsx
scavengr report -i esquema.dbml -o informe.xlsx
```
