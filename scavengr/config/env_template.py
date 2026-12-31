"""La plantilla de configuración: lo que escribe ``scavengr init`` y el
``.env.example``.

Una sola fuente para los dos; una prueba exige que ``.env.example`` sea idéntico.
"""

ENV_TEMPLATE = """\
# Scavengr: configuración de la conexión
#
# Plantilla sin credenciales. Créala con "scavengr init" (o copia .env.example
# como .env) y no versiones el .env: lleva la contraseña. En Linux y macOS:
# chmod 600 .env
#
# Sin --env-file, cada variable sale del primer lugar que la defina: las variables del
# proceso, .env.local, .env y ~/.scavengr.env. Con --env-file se lee solo ese archivo.
# Detalle: https://scavengr.jsonrivera.dev/docs/guide/configuration/

# ---------------------------------------------------------------------------
# Conexión (obligatorias)
# ---------------------------------------------------------------------------

# Motor: postgresql, mysql (también para MariaDB) o mssql (SQL Server)
DB_TYPE=postgresql

# Servidor. En SQL Server, sin DB_PORT, admite una instancia con nombre:
# servidor\\SQLEXPRESS
DB_HOST=localhost

# Base de datos
DB_NAME=mi_base

# Usuario. Mejor uno de solo lectura: Scavengr solo consulta el catálogo de la base
DB_USER=lector

# Contraseña. Con # o espacios, entre comillas simples: DB_PASSWORD='a #b c'
# Con una comilla simple, entre comillas dobles. Los ; y las llaves no necesitan nada
DB_PASSWORD=cambia-esta-contraseña

# ---------------------------------------------------------------------------
# Conexión (opcionales)
# ---------------------------------------------------------------------------

# Puerto. Sin definir: 5432 (PostgreSQL), 3306 (MySQL/MariaDB) o 1433 (SQL Server).
# Tiene que ser un número; si no lo es, extract falla en lugar de usar el de por defecto
# DB_PORT=5432

# Solo SQL Server: el driver ODBC. Sin definir, "SQL Server", el antiguo de Windows.
# "scavengr info" lista los drivers instalados
# DB_DRIVER=ODBC Driver 18 for SQL Server

# Solo SQL Server: cifrado de la conexión (yes, no o strict). Sin definir, decide el
# driver: el ODBC 18 cifra y valida el certificado; el 17 no cifra
# DB_ENCRYPT=yes

# Solo SQL Server: yes acepta un certificado autofirmado. Úsalo solo en una red de
# confianza o en pruebas. Sin definir, decide el driver
# DB_TRUST_SERVER_CERTIFICATE=no

# ---------------------------------------------------------------------------
# Salidas (opcionales)
# ---------------------------------------------------------------------------

# Nombre del sistema: va como Project en el DBML y como sistema origen en el
# diccionario. Sin definir: Sistema de Base de Datos
# SOURCE_SYSTEM_NAME=Mi Sistema

# Prefijo del archivo que escribe extract sin -o: <prefijo>_extracted.dbml.
# Sin definir: diccionario_datos
# OUTPUT_FILE_PREFIX=diccionario_datos

# ---------------------------------------------------------------------------
# Reglas de clasificación (opcional)
# ---------------------------------------------------------------------------

# Reglas propias en YAML (scavengr.rules/v1) que se suman a las incluidas en extract,
# dictionary y report. Varios archivos, separados por comas; --rules las reemplaza.
# Detalle: https://scavengr.jsonrivera.dev/docs/guide/rules/
# SCAVENGR_RULES=reglas/mi-empresa.yaml

# ---------------------------------------------------------------------------
# Muestreo (opcional, solo con extract --sample)
# ---------------------------------------------------------------------------

# Filas que lee el muestreo de cada tabla (1 a 10000) y tiempo límite de cada consulta
# en segundos (0.1 a 60). Sin definir: 1000 y 5. --sample-rows y --sample-timeout
# las reemplazan. El muestreo necesita permiso SELECT y guarda solo conteos de
# patrones, nunca valores.
# SCAVENGR_SAMPLE_ROWS=1000
# SCAVENGR_SAMPLE_TIMEOUT=5

# ---------------------------------------------------------------------------
# Estas NO van en un .env
# ---------------------------------------------------------------------------
# Las lee la consola del proceso, no la configuración de la conexión: escritas aquí no
# tienen efecto. Defínelas en tu perfil (~/.bashrc, ~/.zshrc o $PROFILE en PowerShell)
# o antes del comando.
#
# SCAVENGR_CACHE_DIR    Carpeta de la caché de extract --cache
# SCAVENGR_CONFIG_DIR   Carpeta de configuración del usuario (hoy, la marca de la
#                       bienvenida)
# SCAVENGR_NO_WELCOME   1 omite la bienvenida del primer uso
# NO_COLOR              Cualquier valor apaga los colores
# FORCE_COLOR           Cualquier valor fuerza los colores aunque la salida no sea
#                       una terminal
# SCAVENGR_FORCE_COLOR  1 fuerza los colores y 0 los apaga, solo en Scavengr

# ---------------------------------------------------------------------------
# Ejemplos
# ---------------------------------------------------------------------------
# Solo para la sesión actual de la consola:
#
#   PowerShell:
#     PS> $env:SCAVENGR_CACHE_DIR = "$env:TEMP\\scavengr_cache"
#     PS> scavengr extract --cache -o esquema.dbml
#   Linux y macOS:
#     $ export SCAVENGR_CACHE_DIR="${TMPDIR:-/tmp}/scavengr_cache"
#     $ scavengr extract --cache -o esquema.dbml
#
# Solo para un comando (Linux y macOS), sin colores ni tablas en la terminal:
#     $ NO_COLOR=1 scavengr info
#
# Siempre: agrega la línea a tu perfil y abre una terminal nueva
#   PowerShell (notepad $PROFILE):  $env:SCAVENGR_NO_WELCOME = "1"
#   bash o zsh (~/.bashrc o ~/.zshrc): export SCAVENGR_CONFIG_DIR="$HOME/.scavengr"
"""
