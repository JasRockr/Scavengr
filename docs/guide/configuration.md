# Configuración

Scavengr lee la conexión de variables de entorno o de archivos `.env`.

## Crear el archivo

```bash
scavengr init            # crea .env en el directorio actual
scavengr init --global   # crea ~/.scavengr.env
```

Si el archivo ya existe, `init` pregunta antes de sobrescribirlo. También puedes copiar [`.env.example`](https://github.com/JasRockr/Scavengr/blob/main/.env.example) del repositorio.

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
| `SOURCE_SYSTEM_NAME` | No | Nombre del sistema en el diccionario (`Sistema de Base de Datos`) |
| `SOURCE_SYSTEM_VERSION` | No | Versión del sistema (`1.0`) |
| `SOURCE_ENVIRONMENT` | No | Entorno (`production`) |
| `OUTPUT_FILE_PREFIX` | No | Prefijo del archivo que genera `extract` sin `-o` (`diccionario_datos`) |

En SQL Server, sin `DB_PORT` el host va solo, así que puedes usar una instancia con nombre (`DB_HOST=servidor\SQLEXPRESS`). Con el driver `ODBC Driver 18 for SQL Server` la conexión se cifra por defecto y el certificado del servidor tiene que ser válido; si es autofirmado, añade `DB_TRUST_SERVER_CERTIFICATE=yes`, solo en una red de confianza.

Si la contraseña lleva `#` o espacios, escríbela entre comillas simples: `DB_PASSWORD='a #b c'`; si lleva una comilla simple, usa comillas dobles. Los `;` y las llaves no necesitan nada: Scavengr los escapa en la cadena ODBC.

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
- Usa un usuario sin permisos de escritura: Scavengr solo hace consultas de lectura, pero no abre la sesión en modo de solo lectura.
- En PostgreSQL, un usuario que no es dueño de las tablas no ve sus PK ni FK en `information_schema`, y la extracción sale incompleta sin avisar (hallazgo C3).

## Si no conecta

1. Mira la línea `Configuración cargada desde:` que muestra `extract`: ahí ves qué archivos se leyeron, del de más prioridad al de menos. Recuerda que las variables del proceso ganan a todos ellos si no usas `--env-file`.
2. Confirma que el servidor responde en `DB_PORT`, o en el puerto por defecto del motor si no lo definiste.
3. En SQL Server, confirma que el driver de `DB_DRIVER` está instalado (en Python: `import pyodbc; pyodbc.drivers()`). Si el error habla del certificado, revisa `DB_ENCRYPT` y `DB_TRUST_SERVER_CERTIFICATE`.
