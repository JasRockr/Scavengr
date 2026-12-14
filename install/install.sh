#!/bin/sh
# Instalador de Scavengr para Linux y macOS.
#
#   curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh
#   curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh -s -- --engines postgres --yes
#   curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh -s -- --uninstall
#
# Antes de cambiar nada muestra un plan y pide confirmación. No pide permisos de
# administrador ni envía datos: solo consulta la versión publicada en PyPI. Instala
# Scavengr aislado con uv (si lo tienes) o pipx. Lee este script antes de ejecutarlo:
# https://github.com/JasRockr/Scavengr/blob/main/install/install.sh
set -eu

MIN_VERSION="0.0.5"
PYPI_URL="${SCAVENGR_PYPI_URL:-https://pypi.org/pypi/scavengr/json}"
DOCS_URL="https://scavengr.jsonrivera.dev/docs/guide/installation/"
ODBC_URL="https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server"
REPO_URL="https://github.com/JasRockr/Scavengr"

ENGINES=""
ENGINES_SET=0
YES=0
DRY_RUN=0
FROM=""
PYTHON=""
REMOVE_PREVIOUS=0
MODIFY_PATH=1
UNINSTALL=0

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    ACENTO=$(printf '\033[1;38;2;242;163;58m')
    AVISO=$(printf '\033[33m')
    ERROR=$(printf '\033[1;31m')
    TENUE=$(printf '\033[2m')
    FIN=$(printf '\033[0m')
else
    ACENTO="" AVISO="" ERROR="" TENUE="" FIN=""
fi

say() { printf '%s\n' "$*"; }
title() { printf '\n%s%s%s\n' "$ACENTO" "$*" "$FIN"; }
warn() { printf '%sAviso:%s %s\n' "$AVISO" "$FIN" "$*" >&2; }
fail() {
    printf '%sError:%s %s\n' "$ERROR" "$FIN" "$*" >&2
    exit 1
}

usage() {
    cat <<'EOF'
Instalador de Scavengr (Linux y macOS)

Uso: sh install.sh [opciones]
     curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh -s -- [opciones]

Opciones:
  --engines LISTA     Motores separados por coma: postgres, mysql, mssql, all o none.
                      Sin esta opción, el instalador pregunta.
  --yes               No pregunta: acepta el plan (para CI y scripts).
  --dry-run           Solo muestra el plan; no cambia nada.
  --from ORIGEN       Instala desde una carpeta, un archivo o una URL (git+https://...)
                      en lugar de PyPI.
  --python RUTA       El Python a usar (3.11 o superior). Por defecto, el primero del PATH.
  --remove-previous   Con --yes, quita las instalaciones anteriores hechas con pip.
  --no-modify-path    No agrega la carpeta del comando al PATH de tu perfil.
  --uninstall         Desinstala Scavengr y borra su caché y su configuración. Admite
                      --yes y --dry-run; nunca borra tus .env.
  -h, --help          Muestra esta ayuda y sale.
EOF
}

need_value() {
    [ "$2" -ge 2 ] || fail "$1 necesita un valor (usa --help)"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --engines) need_value "$1" $#; ENGINES=$2; ENGINES_SET=1; shift 2 ;;
        --engines=*) ENGINES=${1#*=}; ENGINES_SET=1; shift ;;
        --from) need_value "$1" $#; FROM=$2; shift 2 ;;
        --from=*) FROM=${1#*=}; shift ;;
        --python) need_value "$1" $#; PYTHON=$2; shift 2 ;;
        --python=*) PYTHON=${1#*=}; shift ;;
        --yes | -y) YES=1; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        --remove-previous) REMOVE_PREVIOUS=1; shift ;;
        --no-modify-path) MODIFY_PATH=0; shift ;;
        --uninstall) UNINSTALL=1; shift ;;
        -h | --help) usage; exit 0 ;;
        *) fail "Opción desconocida: $1 (usa --help)" ;;
    esac
done
if [ "$UNINSTALL" -eq 1 ]; then
    if [ "$ENGINES_SET" -eq 1 ] || [ -n "$FROM" ] || [ -n "$PYTHON" ] || [ "$REMOVE_PREVIOUS" -eq 1 ] || [ "$MODIFY_PATH" -eq 0 ]; then
        fail "--uninstall no se combina con --engines, --from, --python, --remove-previous ni --no-modify-path."
    fi
fi

# Preguntar solo si hay una terminal: con curl | sh, stdin es el script, así que se
# lee de /dev/tty. En un subshell: en dash, un error de redirección sobre ':' (un
# builtin especial) cerraría el script
can_ask() {
    [ "$YES" -eq 0 ] && (: </dev/tty) 2>/dev/null
}

ask() {
    printf '%s ' "$1" >/dev/tty
    IFS= read -r answer </dev/tty || answer=""
    printf '%s' "$answer"
}

yes_no() {
    case "$(ask "$1 [s/N]")" in
        s | S | si | sí | Si | Sí | SI | y | Y | yes) return 0 ;;
        *) return 1 ;;
    esac
}

normalize_engines() {
    result=""
    for engine in $(printf '%s' "$1" | tr ',;' '  ' | tr '[:upper:]' '[:lower:]'); do
        case "$engine" in
            postgres | postgresql | pg) add="postgres" ;;
            mysql | mariadb) add="mysql" ;;
            mssql | sqlserver | sql-server) add="mssql" ;;
            all | todos) add="postgres mysql mssql" ;;
            none | ninguno) add="" ;;
            *) fail "Motor desconocido: $engine (usa postgres, mysql, mssql, all o none)" ;;
        esac
        for item in $add; do
            case " $result " in
                *" $item "*) ;;
                *) result="${result:+$result }$item" ;;
            esac
        done
    done
    printf '%s' "$result"
}

# El intérprete que dejó cada lanzador de pip (la primera línea del lanzador)
owner_python() {
    head -n 1 "$1" 2>/dev/null | sed -n 's/^#![[:space:]]*\([^[:space:]]*\).*/\1/p'
}

# Cada entrada de la caché de Scavengr: 32 caracteres hexadecimales y .json o .pkl. Solo
# esos archivos se borran, aunque la carpeta tenga otros (SCAVENGR_CACHE_DIR puede ser
# una carpeta compartida)
is_cache_entry() {
    printf '%s\n' "${1##*/}" | grep -Eq '^[0-9a-f]{32}\.(json|pkl)$'
}

count_cache_entries() {
    n=0
    if [ -d "$1" ]; then
        for f in "$1"/*; do
            [ -f "$f" ] && is_cache_entry "$f" && n=$((n + 1))
        done
    fi
    printf '%s' "$n"
}

remove_cache_entries() {
    for f in "$1"/*; do
        if [ -f "$f" ] && is_cache_entry "$f"; then
            rm -f "$f" || return 1
        fi
    done
}

entries() {
    if [ "$1" -eq 1 ]; then printf '1 entrada'; else printf '%s entradas' "$1"; fi
}

engine_name() {
    case "$1" in
        postgres) printf 'PostgreSQL' ;;
        mysql) printf 'MySQL/MariaDB' ;;
        mssql) printf 'SQL Server' ;;
    esac
}

# --- 1. Cabecera -------------------------------------------------------------

printf '%s' "$ACENTO"
cat <<'EOF'
   _____
  / ___/_________ __   _____  ____  ____ ______
  \__ \/ ___/ __ `/ | / / _ \/ __ \/ __ `/ ___/
 ___/ / /__/ /_/ /| |/ /  __/ / / / /_/ / /
/____/\___/\__,_/ |___/\___/_/ /_/\__, /_/
                                 /____/
EOF
printf '%s' "$FIN"
say "Instalador de Scavengr: descubre lo que tus bases esconden"
say "${TENUE}Sin permisos de administrador ni telemetría. Nada cambia hasta que aceptes el plan.${FIN}"

# --- Desinstalar -------------------------------------------------------------

if [ "$UNINSTALL" -eq 1 ]; then
    title "Revisión del equipo"
    case "$(uname -s)" in
        Darwin)
            cache_default="$HOME/Library/Caches/Scavengr"
            config_default="$HOME/Library/Application Support/Scavengr" ;;
        *)
            cache_default="${XDG_CACHE_HOME:-$HOME/.cache}/scavengr"
            config_default="${XDG_CONFIG_HOME:-$HOME/.config}/scavengr" ;;
    esac
    CACHE_DIR=${SCAVENGR_CACHE_DIR:-$cache_default}
    CONFIG_DIR=${SCAVENGR_CONFIG_DIR:-$config_default}
    LEGACY_DIR="$(pwd)/.scavengr_cache"
    WELCOME="$CONFIG_DIR/welcome"

    UV=""
    BY_UV=0
    UV_BIN=""
    if command -v uv >/dev/null 2>&1; then
        UV=$(command -v uv)
        if "$UV" tool list 2>/dev/null | grep -q '^scavengr '; then
            BY_UV=1
            UV_BIN=$("$UV" tool dir --bin 2>/dev/null || true)
        fi
    fi
    PY=""
    PIPX_MODE=""
    if command -v pipx >/dev/null 2>&1; then
        PIPX_MODE="command"
    else
        for candidate in python3 python; do
            if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -m pipx --version >/dev/null 2>&1; then
                PY=$(command -v "$candidate")
                PIPX_MODE="module"
                break
            fi
        done
    fi
    u_pipx() {
        if [ "$PIPX_MODE" = "command" ]; then pipx "$@"; else "$PY" -m pipx "$@"; fi
    }
    BY_PIPX=0
    PIPX_BIN=""
    if [ -n "$PIPX_MODE" ] && u_pipx list --short 2>/dev/null | grep -q '^scavengr '; then
        BY_PIPX=1
        PIPX_BIN=$(u_pipx environment --value PIPX_BIN_DIR 2>/dev/null || true)
    fi

    # Lanzadores de pip: los del PATH que no son de uv ni de pipx
    PIP_REMOVE=""
    PIP_MANUAL=""
    old_ifs=$IFS
    IFS=:
    set -f
    for dir in $PATH; do
        [ -n "$dir" ] && [ -f "$dir/scavengr" ] || continue
        if { [ "$BY_UV" -eq 1 ] && [ "$dir" = "$UV_BIN" ]; } || { [ "$BY_PIPX" -eq 1 ] && [ "$dir" = "$PIPX_BIN" ]; }; then
            continue
        fi
        owner=$(owner_python "$dir/scavengr")
        if [ -n "$owner" ] && [ -x "$owner" ] && [ -w "$dir" ]; then
            PIP_REMOVE="${PIP_REMOVE:+$PIP_REMOVE
}$dir/scavengr|$owner"
        else
            PIP_MANUAL="${PIP_MANUAL:+$PIP_MANUAL
}$dir/scavengr|${owner:-el Python que la instaló}"
        fi
    done
    set +f
    IFS=$old_ifs

    N_CACHE=$(count_cache_entries "$CACHE_DIR")
    N_LEGACY=$(count_cache_entries "$LEGACY_DIR")
    HAS_WELCOME=0
    [ -f "$WELCOME" ] && HAS_WELCOME=1

    [ "$BY_UV" -eq 0 ] || say "  Instalado con uv"
    [ "$BY_PIPX" -eq 0 ] || say "  Instalado con pipx"
    if [ -n "$PIP_REMOVE$PIP_MANUAL" ]; then
        printf '%s\n%s\n' "$PIP_REMOVE" "$PIP_MANUAL" | while IFS='|' read -r launcher owner; do
            [ -z "$launcher" ] || say "  Instalado con pip: $launcher"
        done
    fi
    [ -d "$CACHE_DIR" ] && say "  Caché: $CACHE_DIR ($(entries "$N_CACHE"))"
    [ "$N_LEGACY" -eq 0 ] || say "  Caché de versiones anteriores: $LEGACY_DIR ($(entries "$N_LEGACY"))"
    [ "$HAS_WELCOME" -eq 0 ] || say "  Configuración: $CONFIG_DIR"

    if [ "$BY_UV$BY_PIPX" = "00" ] && [ -z "$PIP_REMOVE$PIP_MANUAL" ] && [ "$N_CACHE" -eq 0 ] && [ "$N_LEGACY" -eq 0 ] && [ "$HAS_WELCOME" -eq 0 ]; then
        say "  No encontré nada de Scavengr en este equipo."
        exit 0
    fi

    title "Plan"
    step=0
    plan() {
        step=$((step + 1))
        say "  $step. $*"
    }
    [ "$BY_UV" -eq 0 ] || plan "Quitar Scavengr: uv tool uninstall scavengr"
    [ "$BY_PIPX" -eq 0 ] || plan "Quitar Scavengr: pipx uninstall scavengr"
    if [ -n "$PIP_REMOVE" ]; then
        old_ifs=$IFS
        IFS='
'
        for item in $PIP_REMOVE; do
            IFS=$old_ifs
            plan "Quitar ${item%%|*}: ${item#*|} -m pip uninstall -y scavengr"
            IFS='
'
        done
        IFS=$old_ifs
    fi
    [ "$N_CACHE" -eq 0 ] || plan "Borrar la caché de metadatos ($(entries "$N_CACHE"), la estructura de tus bases que guardó extract --cache): $CACHE_DIR"
    [ "$N_LEGACY" -eq 0 ] || plan "Borrar la caché de versiones anteriores ($(entries "$N_LEGACY")): $LEGACY_DIR"
    [ "$HAS_WELCOME" -eq 0 ] || plan "Borrar la marca de la bienvenida: $WELCOME"
    if [ -n "$PIP_MANUAL" ]; then
        printf '%s\n' "$PIP_MANUAL" | while IFS='|' read -r launcher owner; do
            warn "No puedo quitar $launcher sin permisos de administrador. Para quitarlo: $owner -m pip uninstall scavengr"
        done
    fi
    title "No se tocan"
    if [ -f "$HOME/.scavengr.env" ]; then
        say "  $HOME/.scavengr.env y los .env de tus proyectos: tienen tus credenciales; bórralos tú si ya no los usas."
    else
        say "  Los .env de tus proyectos: tienen tus credenciales; bórralos tú si ya no los usas."
    fi
    say "  Los archivos que generaste (DBML, diccionarios, informes)."
    say "  La carpeta de comandos en el PATH: la comparten uv, pipx y otros programas."
    if [ -n "$UV" ] || [ -n "$PIPX_MODE" ]; then
        say "  uv y pipx: puede que otros programas los usen."
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
        say ""
        say "Modo de prueba (--dry-run): no se cambió nada."
        exit 0
    fi
    if can_ask; then
        say ""
        yes_no "¿Sigo con el plan?" || { say "Cancelado; no se cambió nada."; exit 1; }
    elif [ "$YES" -eq 0 ]; then
        fail "Sin una terminal no puedo preguntar. Usa --yes para aceptar el plan."
    fi

    title "Desinstalando"
    FAILED=""
    if [ "$BY_UV" -eq 1 ]; then
        "$UV" tool uninstall scavengr || FAILED="${FAILED}uv tool uninstall scavengr; "
    fi
    if [ "$BY_PIPX" -eq 1 ]; then
        u_pipx uninstall scavengr || FAILED="${FAILED}pipx uninstall scavengr; "
    fi
    if [ -n "$PIP_REMOVE" ]; then
        old_ifs=$IFS
        IFS='
'
        for item in $PIP_REMOVE; do
            IFS=$old_ifs
            "${item#*|}" -m pip uninstall -y scavengr || FAILED="${FAILED}${item#*|} -m pip uninstall scavengr; "
            IFS='
'
        done
        IFS=$old_ifs
    fi
    for dir in "$CACHE_DIR" "$LEGACY_DIR"; do
        [ "$(count_cache_entries "$dir")" -eq 0 ] && continue
        if remove_cache_entries "$dir"; then
            if rmdir "$dir" 2>/dev/null; then
                say "Borrada: $dir"
            else
                say "Borradas las entradas de la caché; $dir no está vacía (tiene archivos que no son de Scavengr) y se queda."
            fi
        else
            FAILED="${FAILED}borrar la caché de $dir; "
        fi
    done
    if [ "$HAS_WELCOME" -eq 1 ]; then
        if rm -f "$WELCOME"; then
            rmdir "$CONFIG_DIR" 2>/dev/null || say "$CONFIG_DIR no está vacía y se queda."
        else
            FAILED="${FAILED}borrar $WELCOME; "
        fi
    fi
    if [ -n "$FAILED" ]; then
        fail "Quedó sin hacer (el detalle está arriba): ${FAILED%; }"
    fi
    title "Listo"
    say "Scavengr se desinstaló. Abre una terminal nueva para que el comando scavengr deje de aparecer."
    exit 0
fi

# --- 2. Revisión (sin cambiar nada) ------------------------------------------

title "Revisión del equipo"

python_ok() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null
}

PY=""
if [ -n "$PYTHON" ]; then
    command -v "$PYTHON" >/dev/null 2>&1 || fail "No existe el Python indicado: $PYTHON"
    python_ok "$PYTHON" || fail "$PYTHON no es Python 3.11 o superior."
    PY=$(command -v "$PYTHON")
else
    for candidate in python3 python3.14 python3.13 python3.12 python3.11 python; do
        if command -v "$candidate" >/dev/null 2>&1 && python_ok "$candidate"; then
            PY=$(command -v "$candidate")
            break
        fi
    done
fi
if [ -z "$PY" ]; then
    fail "Scavengr necesita Python 3.11 o superior y no lo encontré. Instálalo (https://www.python.org/downloads/ o el gestor de paquetes de tu sistema) y vuelve a ejecutar el instalador. Con otro Python: --python RUTA."
fi
say "  Python:  $("$PY" -c 'import platform; print(platform.python_version())') ($PY)"

TOOL=""
UV=""
if command -v uv >/dev/null 2>&1; then
    UV=$(command -v uv)
    TOOL="uv"
    say "  uv:      $("$UV" --version 2>/dev/null || printf 'presente')"
fi
PIPX_MODE=""
if command -v pipx >/dev/null 2>&1; then
    PIPX_MODE="command"
elif "$PY" -m pipx --version >/dev/null 2>&1; then
    PIPX_MODE="module"
fi
run_pipx() {
    if [ "$PIPX_MODE" = "command" ]; then pipx "$@"; else "$PY" -m pipx "$@"; fi
}
if [ -n "$PIPX_MODE" ]; then
    say "  pipx:    $(run_pipx --version 2>/dev/null || printf 'presente')"
    [ -n "$TOOL" ] || TOOL="pipx"
fi
if [ -z "$TOOL" ]; then
    say "  uv:      no está"
    say "  pipx:    no está (el plan propone instalarlo para tu usuario)"
    TOOL="pipx-new"
fi

# La versión que se va a instalar
if [ -z "$FROM" ]; then
    LATEST=$("$PY" - "$PYPI_URL" <<'EOF'
import json
import sys
import urllib.request

with urllib.request.urlopen(sys.argv[1], timeout=20) as response:  # nosec B310
    print(json.load(response)["info"]["version"])
EOF
    ) || fail "No pude consultar la versión publicada en PyPI ($PYPI_URL). Revisa la conexión, o instala desde el código con --from $REPO_URL/archive/refs/heads/main.zip"
    if ! "$PY" - "$LATEST" "$MIN_VERSION" <<'EOF'
import re
import sys

def release(version):
    return tuple(int(part) for part in re.match(r"\d+(?:\.\d+)*", version).group(0).split("."))

sys.exit(0 if release(sys.argv[1]) >= release(sys.argv[2]) else 1)
EOF
    then
        fail "La versión publicada en PyPI es la $LATEST, anterior a la $MIN_VERSION que instala este script (la $LATEST tiene fallos que la $MIN_VERSION corrige). Mientras se publica, instala desde el código: sh install.sh --from git+$REPO_URL"
    fi
    say "  Versión: $LATEST (PyPI)"
else
    say "  Origen:  $FROM"
fi

# Instalaciones anteriores en el PATH
LAUNCHERS=""
old_ifs=$IFS
IFS=:
set -f
for dir in $PATH; do
    if [ -n "$dir" ] && [ -f "$dir/scavengr" ] && [ -x "$dir/scavengr" ]; then
        case "
$LAUNCHERS
" in
            *"
$dir/scavengr
"*) ;;
            *) LAUNCHERS="${LAUNCHERS:+$LAUNCHERS
}$dir/scavengr" ;;
        esac
    fi
done
set +f
IFS=$old_ifs

UV_TOOL_DIR=""
[ -z "$UV" ] || UV_TOOL_DIR=$("$UV" tool dir 2>/dev/null || true)
PIP_PREVIOUS=""
if [ -z "$LAUNCHERS" ]; then
    say "  Instalaciones anteriores: ninguna en el PATH"
else
    say "  Instalaciones anteriores en el PATH:"
    old_ifs=$IFS
    IFS='
'
    for launcher in $LAUNCHERS; do
        IFS=$old_ifs
        real=$("$PY" -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$launcher")
        version=$(SCAVENGR_NO_WELCOME=1 "$launcher" --version 2>/dev/null | head -n 1 || true)
        kind="pip"
        if [ -n "$UV_TOOL_DIR" ]; then
            case "$real" in "$UV_TOOL_DIR"/*) kind="uv (se actualiza)" ;; esac
        fi
        case "$real" in */pipx/*) kind="pipx (se actualiza)" ;; esac
        if [ "$kind" = "pip" ]; then
            PIP_PREVIOUS="${PIP_PREVIOUS:+$PIP_PREVIOUS
}$launcher"
        fi
        say "    - $launcher: ${version:-versión desconocida}, $kind"
        IFS='
'
    done
    IFS=$old_ifs
fi

# --- 3. Preguntas ------------------------------------------------------------

if [ "$ENGINES_SET" -eq 0 ]; then
    if can_ask; then
        title "¿Qué motores vas a usar?"
        say "  1) PostgreSQL   2) MySQL/MariaDB   3) SQL Server   4) todos"
        choice=$(ask "Escribe los números separados por coma (Enter = ninguno):")
        ENGINES=$(printf '%s' "$choice" | sed -e 's/4/all/g' -e 's/1/postgres/g' -e 's/2/mysql/g' -e 's/3/mssql/g')
    elif [ "$YES" -eq 0 ]; then
        fail "Sin una terminal no puedo preguntar. Usa --yes y --engines (por ejemplo: --engines postgres --yes)."
    fi
fi
ENGINES=$(normalize_engines "$ENGINES")

REMOVE=""
KEEP=""
if [ -n "$PIP_PREVIOUS" ]; then
    old_ifs=$IFS
    IFS='
'
    for launcher in $PIP_PREVIOUS; do
        IFS=$old_ifs
        owner=$(owner_python "$launcher")
        removable=0
        if [ -n "$owner" ] && [ -x "$owner" ] && [ -w "$(dirname "$launcher")" ]; then
            removable=1
        fi
        decided=0
        if [ "$removable" -eq 1 ]; then
            if [ "$REMOVE_PREVIOUS" -eq 1 ]; then
                decided=1
            elif can_ask && yes_no "¿Quito la instalación anterior $launcher?"; then
                decided=1
            fi
        fi
        if [ "$decided" -eq 1 ]; then
            REMOVE="${REMOVE:+$REMOVE
}$owner"
        else
            KEEP="${KEEP:+$KEEP
}$launcher|${owner:-el Python que la instaló}"
        fi
        IFS='
'
    done
    IFS=$old_ifs
fi

# --- 4. Plan -----------------------------------------------------------------

EXTRAS=$(printf '%s' "$ENGINES" | tr ' ' ',')
if [ -z "$FROM" ]; then
    SPEC="scavengr${EXTRAS:+[$EXTRAS]}>=$MIN_VERSION"
else
    case "$FROM" in
        *://* | git+*) SOURCE=$FROM ;;
        *)
            [ -e "$FROM" ] || fail "No existe el origen indicado: $FROM"
            SOURCE=$("$PY" -c 'import pathlib, sys; print(pathlib.Path(sys.argv[1]).resolve().as_uri())' "$FROM")
            ;;
    esac
    SPEC="scavengr${EXTRAS:+[$EXTRAS]} @ $SOURCE"
fi

case "$TOOL" in
    uv) BIN_DIR=$("$UV" tool dir --bin 2>/dev/null || printf '%s' "$HOME/.local/bin") ;;
    pipx) BIN_DIR=$(run_pipx environment --value PIPX_BIN_DIR 2>/dev/null || printf '%s' "$HOME/.local/bin") ;;
    *) BIN_DIR="$HOME/.local/bin" ;;
esac
in_path() {
    case ":$PATH:" in *":$1:"*) return 0 ;; *) return 1 ;; esac
}

title "Plan"
step=0
plan() {
    step=$((step + 1))
    say "  $step. $*"
}
if [ "$TOOL" = "pipx-new" ]; then
    plan "Instalar pipx para tu usuario: $PY -m pip install --user pipx"
fi
if [ -n "$REMOVE" ]; then
    old_ifs=$IFS
    IFS='
'
    for owner in $REMOVE; do
        plan "Quitar la instalación anterior: $owner -m pip uninstall -y scavengr"
    done
    IFS=$old_ifs
fi
case "$TOOL" in
    uv) plan "Instalar Scavengr con uv: uv tool install --force --python $PY \"$SPEC\"" ;;
    *) plan "Instalar Scavengr con pipx: pipx install --force --python $PY \"$SPEC\"" ;;
esac
if [ -n "$ENGINES" ]; then
    names=""
    for engine in $ENGINES; do
        names="${names:+$names, }$(engine_name "$engine")"
    done
    say "     Drivers: $names"
else
    say "     Sin drivers de base de datos (podrás agregarlos después)"
fi
[ ! -e "$BIN_DIR/scavengr" ] || say "     Reemplaza el comando $BIN_DIR/scavengr"
if ! in_path "$BIN_DIR"; then
    if [ "$MODIFY_PATH" -eq 1 ]; then
        case "$TOOL" in
            uv) plan "Agregar $BIN_DIR al PATH de tu perfil de shell: uv tool update-shell" ;;
            *) plan "Agregar $BIN_DIR al PATH de tu perfil de shell: pipx ensurepath" ;;
        esac
    else
        say "     $BIN_DIR no está en el PATH y no se agregará (--no-modify-path)"
    fi
fi
plan "Mostrar el diagnóstico: scavengr info"
if [ -n "$KEEP" ]; then
    old_ifs=$IFS
    IFS='
'
    for item in $KEEP; do
        warn "Se queda la instalación anterior ${item%%|*}. Para quitarla: ${item#*|} -m pip uninstall scavengr"
    done
    IFS=$old_ifs
fi

if [ "$DRY_RUN" -eq 1 ]; then
    say ""
    say "Modo de prueba (--dry-run): no se cambió nada."
    exit 0
fi
if can_ask; then
    say ""
    yes_no "¿Sigo con el plan?" || { say "Cancelado; no se cambió nada."; exit 1; }
fi

# --- 5. Instalación ----------------------------------------------------------

title "Instalando"
if [ "$TOOL" = "pipx-new" ]; then
    if ! "$PY" -m pip install --user pipx; then
        fail "No pude instalar pipx con pip (si tu sistema lo impide, PEP 668). Instálalo con el gestor de paquetes (sudo apt install pipx, sudo dnf install pipx o brew install pipx) o instala uv (https://docs.astral.sh/uv/) y vuelve a ejecutar el instalador."
    fi
    PIPX_MODE="module"
    BIN_DIR=$(run_pipx environment --value PIPX_BIN_DIR 2>/dev/null || printf '%s' "$HOME/.local/bin")
fi
if [ -n "$REMOVE" ]; then
    old_ifs=$IFS
    IFS='
'
    for owner in $REMOVE; do
        IFS=$old_ifs
        "$owner" -m pip uninstall -y scavengr || warn "No pude quitar la instalación de $owner; sigue en el PATH."
        IFS='
'
    done
    IFS=$old_ifs
fi
case "$TOOL" in
    uv) "$UV" tool install --force --python "$PY" "$SPEC" || fail "uv no pudo instalar Scavengr (el detalle está arriba)." ;;
    *) run_pipx install --force --python "$PY" "$SPEC" || fail "pipx no pudo instalar Scavengr (el detalle está arriba)." ;;
esac
if ! in_path "$BIN_DIR" && [ "$MODIFY_PATH" -eq 1 ]; then
    case "$TOOL" in
        uv) "$UV" tool update-shell || warn "No pude agregar $BIN_DIR al PATH; agrégalo a mano." ;;
        *) run_pipx ensurepath || warn "No pude agregar $BIN_DIR al PATH; agrégalo a mano." ;;
    esac
fi

# --- 6. Comprobaciones -------------------------------------------------------

case " $ENGINES " in
    *" mssql "*)
        if command -v odbcinst >/dev/null 2>&1 && odbcinst -q -d 2>/dev/null | grep -qi "ODBC Driver 1[78] for SQL Server"; then
            :
        else
            case "$(uname -s)" in
                Darwin) hint="brew tap microsoft/mssql-release && brew install msodbcsql18" ;;
                *) hint="el paquete msodbcsql18 del repositorio de Microsoft para tu distribución, más unixodbc" ;;
            esac
            warn "SQL Server necesita un driver ODBC de Microsoft y no encontré ninguno. Instala $hint ($ODBC_URL) y define DB_DRIVER=\"ODBC Driver 18 for SQL Server\"."
        fi
        ;;
esac

title "Listo"
if [ -x "$BIN_DIR/scavengr" ]; then
    # Con el PATH que tendrá una terminal nueva, si el plan agregó la carpeta
    info_path=$PATH
    if [ "$MODIFY_PATH" -eq 1 ] && ! in_path "$BIN_DIR"; then
        info_path="$BIN_DIR:$PATH"
    fi
    PATH=$info_path SCAVENGR_NO_WELCOME=1 "$BIN_DIR/scavengr" info || warn "scavengr info terminó con error (el detalle está arriba)."
else
    warn "No encontré el comando en $BIN_DIR/scavengr; revisa la salida de la instalación."
fi
say ""
if ! in_path "$BIN_DIR"; then
    say "Abre una terminal nueva para que el comando scavengr esté en el PATH (o agrega $BIN_DIR)."
fi
say "Primeros pasos: scavengr init, luego scavengr extract -o esquema.dbml"
say "Documentación: $DOCS_URL"
