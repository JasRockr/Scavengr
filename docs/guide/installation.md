# Instalación

Necesitas Python 3.11 o superior. Conviene instalar Scavengr en un entorno virtual:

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

## Desde PyPI

Scavengr no instala drivers de base de datos por defecto. Elige el extra del motor que vas a usar:

```bash
pip install "scavengr[postgres]"     # PostgreSQL (psycopg2-binary)
pip install "scavengr[mysql]"        # MySQL/MariaDB (mysql-connector-python)
pip install "scavengr[mssql]"        # SQL Server (pyodbc)
pip install "scavengr[all-db]"       # los tres
```

!!! note "Versión publicada"
    La versión de PyPI (0.0.4.post1) todavía declara Python 3.8+. La rama `main` ya exige 3.11, porque la 3.10 dejó de recibir parches de seguridad el 1 de octubre de 2026.

### SQL Server

Además de `pyodbc`, necesitas un [driver ODBC de Microsoft](https://learn.microsoft.com/es-es/sql/connect/odbc/download-odbc-driver-for-sql-server) instalado en el sistema. Indica cuál usar con `DB_DRIVER`, por ejemplo `ODBC Driver 18 for SQL Server`; sin esa variable, Scavengr usa el driver `SQL Server`, que solo existe en Windows. Ver [Configuración](configuration.md).

- **Windows:** el instalador de Microsoft (`msodbcsql.msi`).
- **Linux:** el paquete `msodbcsql18` del repositorio de Microsoft para tu distribución, más `unixodbc`.
- **macOS:** `brew install msodbcsql18` desde el tap `microsoft/mssql-release`.

Para ver qué drivers tienes: `python -c "import pyodbc; print(pyodbc.drivers())"`.

## Desde el código

```bash
git clone https://github.com/JasRockr/Scavengr.git
cd Scavengr
```

Crea y activa el entorno virtual como arriba, y luego:

```bash
pip install -e ".[dev,postgres,mysql,mssql]"
pre-commit install
```

## Comprobar

```text
$ scavengr --version
Scavengr 0.0.5
$ scavengr --help
Uso: scavengr [-h] [-v] [--verbose]
              {extract,validate,dictionary,report,cache,init,info} ...
```

Para revisar el entorno completo, usa `scavengr info`. Muestra la versión de Scavengr y de Python, si corre dentro de un venv, si faltan dependencias, qué drivers de base de datos están instalados (y cómo instalar el que falte) y qué archivos `.env` cargaría. En una terminal lo muestra en una tabla, con el nombre en ASCII art; el detalle de cada dato está en [`info`](commands.md#info).

Si la consola dice que `scavengr` no existe, el entorno virtual no está activo o su carpeta de scripts no está en el `PATH`. `python -m scavengr` funciona igual.

Si `scavengr` ejecuta una versión distinta de la que instalaste (por ejemplo, falta un comando que la documentación menciona), probablemente hay otra instalación antes en el `PATH`, como una copia vieja en el Python global. `python -m scavengr info`, con el Python donde instalaste la versión nueva, la detecta y te da el comando para quitarla:

```bash
python -m scavengr info
```

El siguiente paso es [Primeros pasos](quickstart.md).
