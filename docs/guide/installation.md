# Instalación

Necesitas Python 3.11 o superior. La forma recomendada es el instalador, que deja el comando `scavengr` disponible en todo el equipo. Las alternativas, de más a menos cercana a él: [pipx o uv](#con-pipx-o-uv), [pip en un entorno virtual](#con-pip-en-un-entorno-virtual) (para usar Scavengr como librería) y [el código del repositorio](#desde-el-codigo) (para contribuir).

## Con el instalador

El instalador revisa el equipo, te pregunta qué motores vas a usar, te muestra un plan y solo después instala. Usa [uv](https://docs.astral.sh/uv/) si lo tienes y, si no, [pipx](https://pipx.pypa.io/): los dos dejan Scavengr en un entorno propio, sin mezclarlo con otros paquetes de Python. No pide permisos de administrador y no envía datos; solo consulta en PyPI la versión publicada.

=== "Windows (PowerShell)"

    ```powershell
    irm https://scavengr.jsonrivera.dev/install.ps1 | iex
    ```

=== "Linux / macOS"

    ```bash
    curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh
    ```

!!! note "Versión mínima"
    El instalador solo instala la 0.0.5 o una posterior, la primera con las correcciones de la auditoría: si PyPI ofreciera una anterior, se detiene sin cambiar nada. Para instalar desde el código, `--from git+https://github.com/JasRockr/Scavengr` (`-From` en Windows).

Así se ve el plan, en modo de prueba (una ejecución real en Linux):

![El instalador revisa el equipo (Python 3.14, pipx), muestra el plan: instalar Scavengr con pipx con los drivers de PostgreSQL y SQL Server, agregar la carpeta del comando al PATH y mostrar scavengr info, y termina sin cambiar nada](https://scavengr.jsonrivera.dev/assets/capturas/instalador.svg)

El plan tiene estos pasos, y cada uno sale solo si hace falta:

1. Instalar pipx para tu usuario, si no tienes ni uv ni pipx.
2. Quitar una instalación anterior hecha con `pip`, solo si aceptas (o con `--remove-previous`).
3. Instalar Scavengr con los drivers de los motores que elegiste.
4. Agregar la carpeta del comando al `PATH` de tu usuario (`uv tool update-shell` o `pipx ensurepath`), salvo con `--no-modify-path`.
5. Mostrar `scavengr info`.

Si eliges SQL Server, al final revisa si tienes un driver ODBC de Microsoft y, si falta, te dice cómo instalarlo.

### Opciones

| Linux / macOS | Windows | Qué hace |
| --- | --- | --- |
| `--engines` | `-Engines` | Motores separados por coma: `postgres`, `mysql`, `mssql`, `all` o `none`. Sin esta opción, pregunta |
| `--yes` | `-Yes` | No pregunta: acepta el plan (para CI y scripts) |
| `--dry-run` | `-DryRun` | Solo muestra el plan; no cambia nada |
| `--from` | `-From` | Instala desde una carpeta, un archivo o una URL (`git+https://...`) en lugar de PyPI |
| `--python` | `-Python` | El Python a usar (3.11 o superior). Por defecto, el primero que encuentre |
| `--remove-previous` | `-RemovePrevious` | Con `--yes`, quita las instalaciones anteriores hechas con `pip` |
| `--no-modify-path` | `-NoModifyPath` | No agrega la carpeta del comando al `PATH` |
| `--uninstall` | `-Uninstall` | Desinstala Scavengr; ver [Desinstalar](#desinstalar). Se combina solo con `--yes` y `--dry-run` |

Con opciones:

=== "Windows (PowerShell)"

    ```powershell
    & ([scriptblock]::Create((irm https://scavengr.jsonrivera.dev/install.ps1))) -Engines postgres,mssql -DryRun
    ```

=== "Linux / macOS"

    ```bash
    curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh -s -- --engines postgres,mssql --dry-run
    ```

Sin una terminal (CI, un script), el instalador no adivina: hay que pasar `--yes` y `--engines` (`-Yes` y `-Engines`).

### Revisarlo antes de ejecutarlo

Ejecutar un script descargado es darle tu usuario. Puedes leerlo antes: es el mismo de [`install/`](https://github.com/JasRockr/Scavengr/tree/main/install) en el repositorio. Para descargarlo, comprobarlo y ejecutarlo:

=== "Windows (PowerShell)"

    ```powershell
    irm https://scavengr.jsonrivera.dev/install.ps1 -OutFile install.ps1
    irm https://scavengr.jsonrivera.dev/SHA256SUMS
    (Get-FileHash install.ps1 -Algorithm SHA256).Hash.ToLower()
    powershell -ExecutionPolicy Bypass -File install.ps1 -DryRun
    ```

=== "Linux / macOS"

    ```bash
    curl -fsSLO https://scavengr.jsonrivera.dev/install.sh
    curl -fsSL https://scavengr.jsonrivera.dev/SHA256SUMS | sha256sum --check --ignore-missing
    sh install.sh --dry-run
    ```

    En macOS, sin `sha256sum`: `shasum -a 256 install.sh` y compara con la línea de `install.sh` en `SHA256SUMS`.

La huella confirma que la descarga llegó completa y es la que publica el sitio. La confianza en el contenido viene de leerlo: el sitio y el repositorio son del mismo proyecto.

## Con pipx o uv

Si prefieres no ejecutar un script descargado, [pipx](https://pipx.pypa.io/) y [uv](https://docs.astral.sh/uv/) dejan el mismo resultado que el instalador: Scavengr en un entorno propio y el comando `scavengr` en todo el equipo. Elige el driver de cada motor con un extra (`postgres`, `mysql`, `mssql` o `all-db`):

=== "pipx"

    ```bash
    pipx install "scavengr[postgres]"
    pipx install --force "scavengr[postgres,mssql]"   # agregar un motor: repite los que ya tienes
    pipx upgrade scavengr
    pipx uninstall scavengr
    ```

=== "uv"

    ```bash
    uv tool install "scavengr[postgres]"
    uv tool install --force "scavengr[postgres,mssql]"   # agregar un motor: repite los que ya tienes
    uv tool upgrade scavengr
    uv tool uninstall scavengr
    ```

Para instalar desde el código con pipx o uv, la misma orden con el repositorio: `pipx install "scavengr[postgres] @ git+https://github.com/JasRockr/Scavengr"` (o `uv tool install` con el mismo texto).

## Con pip, en un entorno virtual

Para usar Scavengr como librería desde tu código, o fijado a la versión de un proyecto. Crea y activa el entorno virtual:

=== "Windows (PowerShell)"

    ```powershell
    py -m venv .venv
    .venv\Scripts\Activate.ps1
    ```

    Si PowerShell no deja ejecutar el script de activación, permite los scripts locales para tu usuario: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

=== "Windows (cmd)"

    ```bat
    py -m venv .venv
    .venv\Scripts\activate.bat
    ```

=== "Linux / macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    ```

Y elige el extra del motor que vas a usar; sin extra, Scavengr no trae drivers:

```bash
pip install "scavengr[postgres]"     # PostgreSQL (psycopg2-binary)
pip install "scavengr[mysql]"        # MySQL/MariaDB (mysql-connector-python)
pip install "scavengr[mssql]"        # SQL Server (pyodbc)
pip install "scavengr[all-db]"       # los tres
```

El extra `re2` agrega [google-re2](https://pypi.org/project/google-re2/), que necesitan las expresiones regulares de las reglas propias (ver [Reglas de clasificación](rules.md#expresiones-regulares)): `pip install "scavengr[postgres,re2]"`. Si instalaste con el instalador o con pipx, `pipx inject scavengr google-re2`.

El comando `scavengr` existe mientras el entorno esté activo. Scavengr exige Python 3.11 o superior desde la 0.0.5, porque la 3.10 dejó de recibir parches de seguridad el 1 de octubre de 2026; las versiones anteriores declaraban 3.8+ y no tienen las correcciones de la auditoría.

## Desde el código

Para contribuir o probar `main`:

```bash
git clone https://github.com/JasRockr/Scavengr.git
cd Scavengr
```

Crea y activa el entorno virtual como arriba, y luego:

```bash
pip install -e ".[dev,postgres,mysql,mssql]"
pre-commit install
```

El instalador también instala desde el código, sin clonar: `--from git+https://github.com/JasRockr/Scavengr` (`-From` en Windows).

## SQL Server: el driver ODBC

Con cualquier forma de instalar, además de `pyodbc` necesitas un [driver ODBC de Microsoft](https://learn.microsoft.com/es-es/sql/connect/odbc/download-odbc-driver-for-sql-server) instalado en el sistema. El instalador lo revisa y te avisa si falta. Indica cuál usar con `DB_DRIVER`, por ejemplo `ODBC Driver 18 for SQL Server`; sin esa variable, Scavengr usa el driver `SQL Server`, que solo existe en Windows. Ver [Configuración](configuration.md).

- **Windows:** el instalador de Microsoft (`msodbcsql.msi`).
- **Linux:** el paquete `msodbcsql18` del repositorio de Microsoft para tu distribución, más `unixodbc`.
- **macOS:** `brew install msodbcsql18` desde el tap `microsoft/mssql-release`.

`scavengr info` lista los drivers ODBC que tienes.

## Comprobar

```text
$ scavengr --version
Scavengr 0.5.0
$ scavengr --help
Uso: scavengr [-h] [-v] [--verbose]
              {extract,validate,dictionary,report,cache,init,info} ...
```

Para revisar el entorno completo, usa `scavengr info`. Muestra la versión de Scavengr y de Python, si corre dentro de un venv, si faltan dependencias, qué drivers de base de datos están instalados (y cómo instalar el que falte) y qué archivos `.env` cargaría. En una terminal lo muestra en una tabla, con el nombre en ASCII art; el detalle de cada dato está en [`info`](commands.md#info).

Si la consola dice que `scavengr` no existe: con el instalador, pipx o uv, abre una terminal nueva (la carpeta del comando se agregó al `PATH`); con pip, activa el entorno virtual. `python -m scavengr` funciona igual con el Python donde lo instalaste.

Si instalaste con el instalador, uv o pipx, `info` da la orden para agregar el driver que falte con ese mismo gestor, repitiendo los que ya tienes (`pipx install --force "scavengr[postgres,mysql]"`): `pip install` lo instalaría en otro Python.

Si `scavengr` ejecuta una versión distinta de la que instalaste (por ejemplo, falta un comando que la documentación menciona), probablemente hay otra instalación antes en el `PATH`, como una copia vieja en el Python global. `python -m scavengr info`, con el Python donde instalaste la versión nueva, la detecta y te da el comando para quitarla:

```bash
python -m scavengr info
```

## El primer uso

La primera vez que usas Scavengr en una terminal, antes del comando, sale una bienvenida: tres pasos para empezar, qué hace Scavengr con la base y qué drivers tienes. Después sigue el comando de siempre.

![La bienvenida del primer uso: el nombre de Scavengr, los pasos init, extract e info, qué lee de la base y los drivers instalados; después, la salida normal de scavengr validate](https://scavengr.jsonrivera.dev/assets/capturas/bienvenida.svg)

Sale una sola vez. Para recordarlo, Scavengr guarda el archivo `welcome` en tu carpeta de configuración, solo con la versión y la fecha: `%APPDATA%\Scavengr` en Windows, `~/Library/Application Support/Scavengr` en macOS y `~/.config/scavengr` en Linux (`SCAVENGR_CONFIG_DIR` la cambia). Para verla otra vez, borra ese archivo. Nunca sale sin una terminal (un script, CI, la salida redirigida a un archivo), ni con `SCAVENGR_NO_WELCOME=1`.

## Desinstalar

El instalador también desinstala, con un plan antes de borrar nada, igual que al instalar:

=== "Windows (PowerShell)"

    ```powershell
    & ([scriptblock]::Create((irm https://scavengr.jsonrivera.dev/install.ps1))) -Uninstall
    ```

=== "Linux / macOS"

    ```bash
    curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh -s -- --uninstall
    ```

Con `--dry-run` (`-DryRun`) solo muestra el plan, y con `--yes` (`-Yes`) no pregunta. Así se ve en Linux, en una ejecución real en modo de prueba:

```text
$ sh install.sh --uninstall --dry-run
Revisión del equipo
  Caché: /home/ana/.cache/scavengr (1 entrada)
  Configuración: /home/ana/.config/scavengr

Plan
  1. Borrar la caché de metadatos (1 entrada, la estructura de tus bases que guardó extract --cache): /home/ana/.cache/scavengr
  2. Borrar la marca de la bienvenida: /home/ana/.config/scavengr/welcome

No se tocan
  /home/ana/.scavengr.env y los .env de tus proyectos: tienen tus credenciales; bórralos tú si ya no los usas.
  Los archivos que generaste (DBML, diccionarios, informes).
  La carpeta de comandos en el PATH: la comparten uv, pipx y otros programas.

Modo de prueba (--dry-run): no se cambió nada.
```

Qué quita:

- Scavengr, con el gestor que lo instaló: `uv tool uninstall scavengr`, `pipx uninstall scavengr` o, en una instalación de pip, `python -m pip uninstall scavengr` con el Python de esa instalación. Si esa instalación necesita permisos de administrador, no la toca y te da la orden.
- La caché de `extract --cache`, que guarda la estructura de tus bases (nunca datos), y la de versiones anteriores (`.scavengr_cache/`) si está en la carpeta desde donde lo ejecutas. Borra solo las entradas de Scavengr: si la carpeta tiene otros archivos (por ejemplo, porque `SCAVENGR_CACHE_DIR` apunta a una carpeta compartida), los deja y lo dice.
- La carpeta de configuración, con la marca de la bienvenida.

Qué no toca, a propósito:

- Tus `.env`, incluido `~/.scavengr.env`: tienen tus credenciales y son tuyos. El plan los menciona para que decidas.
- Los archivos que generaste: DBML, diccionarios e informes.
- La carpeta de comandos en el `PATH` (`~/.local/bin`): la comparten uv, pipx y otros programas.
- uv y pipx, aunque el instalador haya instalado pipx: puede que otros programas los usen.

### A mano

Si instalaste con pipx, uv o pip, desinstala con el mismo gestor y borra las carpetas de datos:

| | Windows | macOS | Linux |
| --- | --- | --- | --- |
| Caché | `%LOCALAPPDATA%\Scavengr\Cache` | `~/Library/Caches/Scavengr` | `~/.cache/scavengr` |
| Configuración | `%APPDATA%\Scavengr` | `~/Library/Application Support/Scavengr` | `~/.config/scavengr` |

Si definiste `SCAVENGR_CACHE_DIR` o `SCAVENGR_CONFIG_DIR`, son esas carpetas. Con Scavengr todavía instalado, `scavengr cache clear` borra la caché por ti.

El siguiente paso es [Primeros pasos](quickstart.md).
