# Primeros pasos

Esta guía va de la instalación al informe final, con lo que deberías ver en cada paso. Los comandos de Scavengr son iguales en Windows, Linux y macOS; lo que cambia es cómo creas el entorno virtual y cómo defines variables, y para eso cada bloque tiene una pestaña por consola.

## 1. Instalar

Con el instalador, que te pregunta qué motores vas a usar y te muestra un plan antes de cambiar nada:

=== "Windows (PowerShell)"

    ```powershell
    irm https://scavengr.jsonrivera.dev/install.ps1 | iex
    ```

=== "Linux / macOS"

    ```bash
    curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh
    ```

Hasta que se publique la 0.0.5 en PyPI, el instalador se detiene sin cambiar nada y te da la alternativa: instalar desde el código con `--from git+https://github.com/JasRockr/Scavengr` (`-From` en Windows). Si prefieres pipx, uv o pip en un entorno virtual, están en [Instalación](installation.md), con el driver de cada motor.


```text
$ scavengr --version
Scavengr 0.0.5
```

Si la consola responde que `scavengr` no existe, abre una terminal nueva: el instalador agregó la carpeta del comando al `PATH`, y las terminales abiertas antes no lo ven. Si instalaste con pip, activa el entorno virtual. La primera vez que uses Scavengr en una terminal verás una [bienvenida](installation.md#el-primer-uso) antes del comando.

## 2. Configurar la conexión

La forma más simple es un archivo `.env` en el directorio donde vas a trabajar:

```text
$ scavengr init
Configuración local creada: C:\proyectos\mi-bd\.env

Próximos pasos:
   1. Edita el archivo .env de esta carpeta
   2. Completa la conexión: DB_TYPE, DB_HOST, DB_NAME, DB_USER y DB_PASSWORD
   3. Ejecuta: scavengr extract -o esquema.dbml
```

Abre el `.env` y completa `DB_TYPE`, `DB_HOST`, `DB_NAME`, `DB_USER` y `DB_PASSWORD`. Si la base no escucha en el puerto por defecto del motor, quita el `#` de `DB_PORT` y pon el tuyo; cada variable lleva al lado lo que hace. Si prefieres no guardar la contraseña en un archivo, defínela como variable del proceso; gana a los `.env` implícitos:

=== "Windows (PowerShell)"

    ```powershell
    $env:DB_PASSWORD = "mi-contraseña"
    ```

=== "Windows (cmd)"

    ```bat
    set "DB_PASSWORD=mi-contraseña"
    ```

=== "Linux / macOS"

    ```bash
    export DB_PASSWORD='mi-contraseña'
    ```

El orden en que se combinan las variables y los archivos está en [Configuración](configuration.md#que-archivo-gana).

## 3. Extraer el esquema

```text
$ scavengr extract -o esquema.dbml
Configuración cargada desde: C:\proyectos\mi-bd\.env
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
Aviso: La base tiene objetos que esta versión no extrae: 1 tabla particionada, 1 vista, 2 comentarios. Van listados al inicio del DBML.
DBML generado: esquema.dbml (7 tablas, 33 columnas, 4 relaciones, 1,963 bytes)
```

La primera línea dice qué archivos de configuración se leyeron, la segunda a qué base se conecta y la última qué se escribió. Si algo falla, sale una línea `Error: …` y el comando termina con código 1:

```text
$ scavengr extract -o esquema.dbml
Configuración cargada desde: C:\proyectos\mi-bd\.env
Base de datos: postgresql en localhost:5433
Error: No se pudo conectar a PostgreSQL: connection to server at "localhost" (::1), port 5433 failed: Connection refused (0x0000274D/10061)
	Is the server running on that host and accepting TCP/IP connections?
connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused (0x0000274D/10061)
	Is the server running on that host and accepting TCP/IP connections?
```

## 4. Revisar el DBML

```text
$ scavengr validate -i esquema.dbml
Aviso: Tabla 'public.eventos_2026' no tiene primary key definida
Aviso: Tabla 'ventas.items_hist' no tiene primary key definida
DBML válido: esquema.dbml (7 tablas, 4 relaciones)
2 advertencias encontradas (2 tablas sin PK)
```

Las advertencias no hacen fallar el comando. Abre el archivo en [dbdiagram.io](https://dbdiagram.io) para ver el diagrama.

## 5. Diccionario e informe

```text
$ scavengr dictionary -i esquema.dbml -o diccionario.xlsx
Diccionario generado: diccionario.xlsx (33 entradas, EXCEL, 10,112 bytes)

$ scavengr report -i esquema.dbml -o informe.xlsx
Informe generado: informe.xlsx (XLSX, 7 tablas, 33 columnas, calidad 49.39%)
```

Qué trae cada archivo está en [Comandos](commands.md).

## Usarlo en scripts

Todos los comandos terminan con código 0 si salió bien y 1 si no. Los resultados van a la salida estándar y los avisos y errores a la de errores, así que puedes separarlos:

=== "Windows (PowerShell)"

    ```powershell
    scavengr extract --env-file prod.env -o prod.dbml 2> errores.txt
    if ($LASTEXITCODE -ne 0) { Write-Host "Falló la extracción" }
    ```

=== "Windows (cmd)"

    ```bat
    scavengr extract --env-file prod.env -o prod.dbml 2> errores.txt
    if errorlevel 1 echo Falló la extracción
    ```

=== "Linux / macOS"

    ```bash
    scavengr extract --env-file prod.env -o prod.dbml 2> errores.txt \
      || echo "Falló la extracción"
    ```

Al redirigir la salida, los colores se apagan solos. Para apagarlos siempre, define `NO_COLOR=1`.

### Las dos formas de la salida

En una terminal interactiva, Scavengr muestra los resúmenes en tablas, los avisos y errores en paneles, el paso en curso mientras `extract` trabaja y, si un DBML tiene un error de sintaxis, las líneas alrededor del error con la columna marcada. Al redirigir la salida, en CI o con `NO_COLOR`, escribe exactamente los mismos datos en texto plano, una línea por mensaje, que es lo que muestran los ejemplos de esta guía. Para ver las dos con el mismo comando:

=== "Windows (PowerShell)"

    ```powershell
    scavengr info                        # en la terminal: tabla y nombre en ASCII art
    scavengr info > info.txt             # redirigido: una línea por dato
    Get-Content info.txt
    $env:NO_COLOR = "1"; scavengr info   # texto plano también en la terminal
    Remove-Item Env:NO_COLOR
    ```

=== "Linux / macOS"

    ```bash
    scavengr info                  # en la terminal: tabla y nombre en ASCII art
    scavengr info | cat            # redirigido: una línea por dato
    NO_COLOR=1 scavengr info       # texto plano también en la terminal
    ```

Para ver cómo marca un error de sintaxis, valida un DBML con un corchete sin cerrar:

=== "Windows (PowerShell)"

    ```powershell
    "Table ventas.pedidos {`n  id bigint [pk`n  estado varchar(20)`n}" | Set-Content -Encoding utf8 roto.dbml
    scavengr validate -i roto.dbml
    ```

=== "Linux / macOS"

    ```bash
    printf 'Table ventas.pedidos {\n  id bigint [pk\n  estado varchar(20)\n}\n' > roto.dbml
    scavengr validate -i roto.dbml
    ```

Sin terminal sale así:

```text
$ scavengr validate -i roto.dbml
Error: Línea 3, columna 3: Sintaxis DBML inválida: Expected ']', found 'estado'
Error: DBML inválido: roto.dbml (1 error)
```

En una terminal, además, muestra las líneas 1 a 4 del archivo con la 3 marcada y un `^` bajo la columna 3.

## Probar sin una base propia: el laboratorio

El repositorio trae un laboratorio con PostgreSQL 16, MariaDB 10.11 y SQL Server 2022 en Docker. Sirve para probar Scavengr de punta a punta sin tocar una base real. Necesitas Docker (en Windows, Docker Desktop) y el código del repositorio:

```bash
git clone https://github.com/JasRockr/Scavengr.git
cd Scavengr
pip install -e ".[postgres,mysql,mssql]"
docker compose -f tests/lab/docker-compose.yml up -d --wait
```

Los motores escuchan en puertos no estándar a propósito: PostgreSQL en 5433, MariaDB en 3307 y SQL Server en 14333. Crea un archivo de configuración para PostgreSQL:

=== "Windows (PowerShell)"

    ```powershell
    @"
    DB_TYPE=postgresql
    DB_HOST=localhost
    DB_PORT=5433
    DB_NAME=scv
    DB_USER=postgres
    DB_PASSWORD=postgres
    "@ | Set-Content -Encoding ascii lab-pg.env
    ```

=== "Windows (cmd)"

    ```bat
    (
    echo DB_TYPE=postgresql
    echo DB_HOST=localhost
    echo DB_PORT=5433
    echo DB_NAME=scv
    echo DB_USER=postgres
    echo DB_PASSWORD=postgres
    ) > lab-pg.env
    ```

=== "Linux / macOS"

    ```bash
    cat > lab-pg.env <<'EOF'
    DB_TYPE=postgresql
    DB_HOST=localhost
    DB_PORT=5433
    DB_NAME=scv
    DB_USER=postgres
    DB_PASSWORD=postgres
    EOF
    ```

Y recorre los cuatro comandos:

```text
$ scavengr extract --env-file lab-pg.env -o lab.dbml
Configuración cargada desde: lab-pg.env
Base de datos: postgresql en localhost:5433
Sesión de solo lectura: Scavengr no puede modificar la base.
Aviso: La base tiene objetos que esta versión no extrae: 1 tabla particionada, 1 vista, 2 comentarios. Van listados al inicio del DBML.
DBML generado: lab.dbml (7 tablas, 33 columnas, 4 relaciones, 1,963 bytes)

$ scavengr validate -i lab.dbml
$ scavengr dictionary -i lab.dbml -o lab.xlsx
$ scavengr report -i lab.dbml -o lab-informe.xlsx
```

Para MariaDB usa `DB_TYPE=mysql`, `DB_HOST=127.0.0.1`, `DB_PORT=3307` y el usuario `root` con contraseña `root`. Para SQL Server, `DB_TYPE=mssql`, `DB_PORT=14333`, el usuario `sa` con contraseña `Scavengr_Lab_2026!`, `DB_DRIVER` con el driver ODBC que tengas instalado y `DB_TRUST_SERVER_CERTIFICATE=yes`. La primera vez, SQL Server necesita cargar su esquema:

```bash
docker compose -f tests/lab/docker-compose.yml exec -T mssql /opt/mssql-tools18/bin/sqlcmd -C -S localhost -U sa -P "Scavengr_Lab_2026!" -i /lab/mssql.sql
```

Estas credenciales son públicas y solo existen en el laboratorio. Para apagarlo: `docker compose -f tests/lab/docker-compose.yml down`.

!!! note "Lo que todavía falta"
    Los DBML de los tres motores son válidos para el parser oficial, y ninguna columna se pierde entre `extract`, `dictionary` y `report`. La clasificación de sensibilidad se basa solo en el nombre de la columna y en un catálogo fijo en el código: un nombre que no está en el catálogo queda en BAJO. Las reglas configurables y el muestreo opcional de valores llegan en la Fase 1 (C5). La lista completa está en el [README](https://github.com/JasRockr/Scavengr#estado-del-proyecto).
