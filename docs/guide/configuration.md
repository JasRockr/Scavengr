# Configuración

Scavengr lee la conexión de variables de entorno o de archivos `.env`.

## Crear el archivo

```bash
scavengr init            # crea .env en el directorio actual
scavengr init --global   # crea ~/.scavengr.env
```

Si el archivo ya existe, `init` pregunta antes de sobrescribirlo. `init` escribe la misma plantilla que [`.env.example`](https://github.com/JasRockr/Scavengr/blob/main/.env.example) del repositorio: cada variable con lo que hace y su valor por defecto, las opcionales comentadas.

El archivo puede estar en UTF-8, con o sin BOM, o en UTF-16, que es lo que escribe `echo … > .env` en Windows PowerShell 5.1. Si está en otra codificación, `extract` falla con un mensaje que lo dice.

## Sin archivo: variables del proceso

También puedes definir las variables en la consola. Duran lo que dure la sesión:

=== "Windows (PowerShell)"

    ```powershell
    $env:DB_TYPE = "postgresql"
    $env:DB_HOST = "localhost"
    $env:DB_PORT = "5432"
    $env:DB_NAME = "mi_bd"
    $env:DB_USER = "lector"
    $env:DB_PASSWORD = "mi-contraseña"
    scavengr extract -o esquema.dbml
    ```

=== "Windows (cmd)"

    ```bat
    set DB_TYPE=postgresql
    set DB_HOST=localhost
    set DB_PORT=5432
    set DB_NAME=mi_bd
    set DB_USER=lector
    set "DB_PASSWORD=mi-contraseña"
    scavengr extract -o esquema.dbml
    ```

=== "Linux / macOS"

    ```bash
    export DB_TYPE=postgresql DB_HOST=localhost DB_PORT=5432 DB_NAME=mi_bd DB_USER=lector
    export DB_PASSWORD='mi-contraseña'
    scavengr extract -o esquema.dbml
    ```

Sin archivos `.env`, `extract` lo dice en la primera línea. Así sale contra el laboratorio (con `DB_PORT=5433`):

```text
$ scavengr extract -o esquema.dbml
Configuración: variables del proceso (no hay archivos .env)
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
DBML generado: esquema.dbml (9 tablas, 38 columnas, 4 relaciones, 4,861 bytes)
```

En cmd, escribe `set "VARIABLE=valor"` con comillas cuando el valor lleva `&`, `|`, `<`, `>` o `^`; en PowerShell y en bash, usa comillas simples si lleva `$`.

## Variables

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
| `SOURCE_SYSTEM_NAME` | No | Nombre del sistema: el `Project` del DBML y el sistema origen del diccionario (`Sistema de Base de Datos`) |
| `OUTPUT_FILE_PREFIX` | No | Prefijo del archivo que genera `extract` sin `-o`: `<prefijo>_extracted.dbml` (`diccionario_datos`) |
| `SCAVENGR_RULES` | No | Reglas de clasificación propias para `extract`, `dictionary` y `report`, separadas por comas; `--rules` las reemplaza (ver [Reglas de clasificación](rules.md)) |
| `SCAVENGR_SAMPLE_ROWS` | No | Con `extract --sample`, filas por tabla: de 1 a 10 000 (`1000`); `--sample-rows` la reemplaza |
| `SCAVENGR_SAMPLE_TIMEOUT` | No | Con `extract --sample`, tiempo límite de cada consulta en segundos: de 0.1 a 60 (`5`); `--sample-timeout` la reemplaza |

`SOURCE_SYSTEM_VERSION` y `SOURCE_ENVIRONMENT` ya no son opciones: ninguna salida las usó nunca. Si siguen en tu configuración, `extract` y `dictionary` avisan que no tienen efecto; puedes quitarlas.

En SQL Server, sin `DB_PORT` el host va solo, así que puedes usar una instancia con nombre (`DB_HOST=servidor\SQLEXPRESS`). Con el driver `ODBC Driver 18 for SQL Server` la conexión se cifra por defecto y el certificado del servidor tiene que ser válido; si es autofirmado, añade `DB_TRUST_SERVER_CERTIFICATE=yes`, solo en una red de confianza.

Si la contraseña lleva `#` o espacios, escríbela entre comillas simples: `DB_PASSWORD='a #b c'`; si lleva una comilla simple, usa comillas dobles. Los `;` y las llaves no necesitan nada: Scavengr los escapa en la cadena ODBC.

## Variables de la consola (no van en un `.env`)

Estas las lee la consola del proceso, no la configuración de la conexión: escritas en un `.env` no tienen efecto. Defínelas en tu perfil (`~/.bashrc`, `~/.zshrc` o `$PROFILE` en PowerShell) o antes del comando.

| Variable | Para qué sirve |
| --- | --- |
| `SCAVENGR_CACHE_DIR` | Carpeta de la caché de `extract --cache` (por defecto, la del sistema; `scavengr cache info` la muestra) |
| `SCAVENGR_CONFIG_DIR` | Carpeta de configuración del usuario; hoy guarda solo la marca de la [bienvenida](installation.md#el-primer-uso) |
| `SCAVENGR_NO_WELCOME` | `1` omite la bienvenida del primer uso |
| `NO_COLOR` | Cualquier valor apaga los colores, las tablas y los paneles |
| `FORCE_COLOR` | Cualquier valor fuerza los colores aunque la salida no sea una terminal |
| `SCAVENGR_FORCE_COLOR` | `1` fuerza los colores y `0` los apaga, solo en Scavengr |

`SCAVENGR_CACHE_DIR` y `SCAVENGR_CONFIG_DIR` aceptan variables de entorno y `~`, como las [rutas de los comandos](commands.md#rutas); una variable sin definir es un error, no una carpeta con ese nombre.

=== "Windows (PowerShell)"

    ```powershell
    # Solo en esta sesión
    $env:SCAVENGR_CACHE_DIR = "$env:TEMP\scavengr_cache"
    scavengr extract --cache -o esquema.dbml
    # Siempre: agrega la línea a tu perfil (notepad $PROFILE) y abre una terminal nueva
    $env:SCAVENGR_NO_WELCOME = "1"
    ```

=== "Linux / macOS"

    ```bash
    # Solo en esta sesión
    export SCAVENGR_CACHE_DIR="${TMPDIR:-/tmp}/scavengr_cache"
    scavengr extract --cache -o esquema.dbml
    # Solo para un comando
    NO_COLOR=1 scavengr info
    # Siempre: agrega la línea a ~/.bashrc o ~/.zshrc y abre una terminal nueva
    export SCAVENGR_CONFIG_DIR="$HOME/.scavengr"
    ```

## Qué archivo gana

Con `--env-file`, Scavengr lee **solo ese archivo**. Las variables del proceso completan lo que el archivo no defina (por ejemplo, `DB_PASSWORD` desde un gestor de secretos), pero si el archivo define una variable, gana el archivo. `.env.local`, `.env` y `~/.scavengr.env` no se leen. Si el archivo no existe, `extract` falla en lugar de buscar otro.

Sin `--env-file`, cada variable sale del primer nivel que la defina, en este orden:

1. Las variables del proceso (`export DB_HOST=…` o `$env:DB_HOST = "…"`).
2. `.env.local` del directorio actual.
3. `.env` del directorio actual.
4. `~/.scavengr.env`.

Los niveles se combinan variable por variable: puedes tener las credenciales en `~/.scavengr.env` y cambiar solo `DB_HOST` en el `.env` del proyecto.

Scavengr lee los archivos sin modificar las variables de entorno del proceso. `DB_PORT` tiene que ser un número; si no lo es, `extract` falla en lugar de usar el puerto por defecto.

## Varias bases

```bash
scavengr extract --env-file prod.env -o esquema-prod.dbml
scavengr extract --env-file dev.env -o esquema-dev.dbml
```

Cada comando usa solo su archivo, aunque en el directorio haya un `.env` o tengas un `~/.scavengr.env`.

## Seguridad

- No versiones los `.env`; el `.gitignore` del proyecto ya los excluye.
- En Linux/macOS, `chmod 600 .env`.
- Usa un usuario sin permisos de escritura. Scavengr solo hace consultas de lectura y, en PostgreSQL y MySQL/MariaDB, abre la sesión en modo de solo lectura: una escritura fallaría aunque el usuario pudiera hacerla. SQL Server no tiene ese modo; si el usuario puede escribir, `extract` lo avisa (para un usuario de solo lectura: `ALTER ROLE db_datareader ADD MEMBER lector;`).
- Un usuario con solo `SELECT` ve las mismas tablas, PK y FK que el dueño. Lo que no pueda ver, `extract` lo avisa: en SQL Server, por ejemplo, los valores por defecto necesitan el permiso `VIEW DEFINITION` (`GRANT VIEW DEFINITION TO lector;`).

## Si no conecta

1. Mira la primera línea que muestra `extract`: `Configuración cargada desde:` lista los archivos que se leyeron, del de más prioridad al de menos, y `Configuración: variables del proceso` indica que no se leyó ninguno. Recuerda que las variables del proceso ganan a todos ellos si no usas `--env-file`.
2. Confirma que el servidor responde en `DB_PORT`, o en el puerto por defecto del motor si no lo definiste.
3. En SQL Server, el driver de `DB_DRIVER` tiene que estar instalado. Si no lo está, `extract` lo dice antes de conectar y nombra los que hay, por ejemplo: `Error: El driver ODBC «ODBC Driver 18 for SQL Server» no está instalado. Los de SQL Server que hay: SQL Server, ODBC Driver 17 for SQL Server, SQL Server Native Client 11.0. Revisa DB_DRIVER; scavengr info muestra los drivers ODBC del equipo.` Si el error habla del certificado, revisa `DB_ENCRYPT` y `DB_TRUST_SERVER_CERTIFICATE`.
