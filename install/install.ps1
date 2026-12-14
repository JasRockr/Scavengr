<#
.SYNOPSIS
    Instalador de Scavengr para Windows.

.DESCRIPTION
    irm https://scavengr.jsonrivera.dev/install.ps1 | iex

    Con opciones:
    & ([scriptblock]::Create((irm https://scavengr.jsonrivera.dev/install.ps1))) -Engines postgres -Yes

    Para desinstalar:
    & ([scriptblock]::Create((irm https://scavengr.jsonrivera.dev/install.ps1))) -Uninstall

    Antes de cambiar nada muestra un plan y pide confirmacion. No pide permisos de
    administrador ni envia datos: solo consulta la version publicada en PyPI. Instala
    Scavengr aislado con uv (si lo tienes) o pipx. Lee este script antes de ejecutarlo:
    https://github.com/JasRockr/Scavengr/blob/main/install/install.ps1

    El archivo es solo ASCII a proposito: Windows PowerShell 5.1 puede leer mal un
    script UTF-8 descargado con irm. Las tildes de los mensajes van como \u00f3 y las
    convierte la funcion T.

.PARAMETER Engines
    Motores: postgres, mysql, mssql, all o none. Sin este parametro, el instalador pregunta.
.PARAMETER Yes
    No pregunta: acepta el plan (para CI y scripts).
.PARAMETER DryRun
    Solo muestra el plan; no cambia nada.
.PARAMETER From
    Instala desde una carpeta, un archivo o una URL (git+https://...) en lugar de PyPI.
.PARAMETER Python
    El Python a usar (3.11 o superior). Por defecto, el del lanzador py o el primero del PATH.
.PARAMETER RemovePrevious
    Con -Yes, quita las instalaciones anteriores hechas con pip.
.PARAMETER NoModifyPath
    No agrega la carpeta del comando al PATH del usuario.
.PARAMETER Uninstall
    Desinstala Scavengr y borra su cache y su configuracion. Admite -Yes y -DryRun;
    nunca borra tus .env.
#>
# Write-Host a proposito: el instalador escribe en la pantalla, y lo que va a la salida
# de una funcion se mezclaria con lo que esta devuelve
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingWriteHost', '', Justification = 'Interfaz del instalador en la consola')]
param(
    [string[]]$Engines,
    [switch]$Yes,
    [switch]$DryRun,
    [string]$From,
    [string]$Python,
    [switch]$RemovePrevious,
    [switch]$NoModifyPath,
    [switch]$Uninstall,
    [switch]$Help
)

function Install-Scavengr {
    param(
        [string[]]$Engines,
        [bool]$EnginesSet,
        [bool]$Yes,
        [bool]$DryRun,
        [string]$From,
        [string]$Python,
        [bool]$RemovePrevious,
        [bool]$NoModifyPath,
        [bool]$Uninstall
    )

    # Los programas nativos se revisan por $LASTEXITCODE; su stderr no es un error de PowerShell
    $ErrorActionPreference = 'Continue'
    $MinVersion = '0.0.5'
    $PypiUrl = if ($env:SCAVENGR_PYPI_URL) { $env:SCAVENGR_PYPI_URL } else { 'https://pypi.org/pypi/scavengr/json' }
    $DocsUrl = 'https://scavengr.jsonrivera.dev/docs/guide/installation/'
    $OdbcUrl = 'https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server'
    $RepoUrl = 'https://github.com/JasRockr/Scavengr'

    $vt = $false
    try { $vt = [bool]$Host.UI.SupportsVirtualTerminal } catch { $vt = $false }
    $color = (-not $env:NO_COLOR) -and (-not [Console]::IsOutputRedirected)
    $esc = [char]27

    function T([string]$Text) { [regex]::Unescape($Text) }
    function Say([string]$Text) { Write-Host $Text }
    function Accent([string]$Text) {
        if ($color -and $vt) { Write-Host "$esc[1;38;2;242;163;58m$Text$esc[0m" }
        elseif ($color) { Write-Host $Text -ForegroundColor DarkYellow }
        else { Write-Host $Text }
    }
    function Title([string]$Text) { Write-Host ''; Accent $Text }
    function Warn([string]$Text) {
        if ($color) { Write-Host 'Aviso: ' -ForegroundColor Yellow -NoNewline; Write-Host $Text }
        else { Write-Host "Aviso: $Text" }
    }
    function Fail([string]$Text) {
        [Console]::Error.WriteLine("Error: $Text")
        throw 'scavengr-install-stop'
    }
    function CanAsk {
        (-not $Yes) -and [Environment]::UserInteractive -and (-not [Console]::IsInputRedirected)
    }
    function YesNo([string]$Question) {
        $answer = Read-Host "$Question [s/N]"
        return $answer -match '^(s|si|y|yes)$' -or $answer -eq (T 's\u00ed')
    }

    # Para Windows: en Linux y macOS (pwsh) faltarian el registro de ODBC y los .exe
    if ($PSVersionTable.PSEdition -eq 'Core' -and -not $IsWindows) {
        Fail 'install.ps1 es para Windows. En Linux y macOS usa install.sh: curl -fsSL https://scavengr.jsonrivera.dev/install.sh | sh'
    }
    if ($Uninstall -and ($EnginesSet -or $From -or $Python -or $RemovePrevious -or $NoModifyPath)) {
        Fail '-Uninstall no se combina con -Engines, -From, -Python, -RemovePrevious ni -NoModifyPath.'
    }

    function Test-SameDir([string]$A, [string]$B) {
        $A.TrimEnd('\', '/') -ieq $B.TrimEnd('\', '/')
    }
    function Test-InPath([string]$Dir) {
        foreach ($entry in ($env:Path -split ';')) { if ($entry -and (Test-SameDir $entry $Dir)) { return $true } }
        return $false
    }

    # --- 1. Cabecera -----------------------------------------------------------
    Accent @'
   _____
  / ___/_________ __   _____  ____  ____ ______
  \__ \/ ___/ __ `/ | / / _ \/ __ \/ __ `/ ___/
 ___/ / /__/ /_/ /| |/ /  __/ / / / /_/ / /
/____/\___/\__,_/ |___/\___/_/ /_/\__, /_/
                                 /____/
'@
    Say 'Instalador de Scavengr: descubre lo que tus bases esconden'
    Say (T 'Sin permisos de administrador ni telemetr\u00eda. Nada cambia hasta que aceptes el plan.')

    # --- Desinstalar -----------------------------------------------------------
    if ($Uninstall) {
        Title (T 'Revisi\u00f3n del equipo')
        $localApp = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { Join-Path $HOME 'AppData\Local' }
        $roaming = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $HOME 'AppData\Roaming' }
        $cacheDefault = Join-Path $localApp 'Scavengr\Cache'
        $cacheDir = if ($env:SCAVENGR_CACHE_DIR) { $env:SCAVENGR_CACHE_DIR } else { $cacheDefault }
        $configDir = if ($env:SCAVENGR_CONFIG_DIR) { $env:SCAVENGR_CONFIG_DIR } else { Join-Path $roaming 'Scavengr' }
        $legacyDir = Join-Path (Get-Location).ProviderPath '.scavengr_cache'
        $welcome = Join-Path $configDir 'welcome'

        # Cada entrada de la cache: 32 caracteres hexadecimales y .json o .pkl. Solo esos
        # archivos se borran, aunque la carpeta tenga otros (SCAVENGR_CACHE_DIR puede ser
        # una carpeta compartida)
        function Get-CacheEntry([string]$Dir) {
            if (-not (Test-Path -LiteralPath $Dir -PathType Container)) { return @() }
            @(Get-ChildItem -LiteralPath $Dir -File -Force -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -cmatch '^[0-9a-f]{32}\.(json|pkl)$' })
        }
        function Format-Entry([int]$N) { if ($N -eq 1) { '1 entrada' } else { "$N entradas" } }
        function Remove-IfEmpty {
            [CmdletBinding(SupportsShouldProcess)]
            param([string]$Dir)
            if ((Test-Path -LiteralPath $Dir -PathType Container) -and
                -not (Get-ChildItem -LiteralPath $Dir -Force -ErrorAction SilentlyContinue) -and
                $PSCmdlet.ShouldProcess($Dir, 'Remove-Item')) {
                Remove-Item -LiteralPath $Dir -ErrorAction SilentlyContinue
                return $true
            }
            return $false
        }

        $uvExe = $null; $byUv = $false; $uvBin = $null
        $uvCmd = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($uvCmd) {
            $uvExe = $uvCmd.Source
            $uvList = @(& $uvExe tool list 2>$null)
            if ($uvList -match '^scavengr ') {
                $byUv = $true
                $uvBin = (@(& $uvExe tool dir --bin 2>$null) | Select-Object -Last 1)
            }
        }
        $pipxExe = $null; $pipxPy = $null
        $pipxFound = Get-Command pipx -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($pipxFound) { $pipxExe = $pipxFound.Source }
        else {
            foreach ($candidate in @('python', 'py')) {
                if (-not (Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue)) { continue }
                & $candidate -m pipx --version *> $null
                if ($LASTEXITCODE -eq 0) { $pipxPy = $candidate; break }
            }
        }
        function Invoke-Pipx { if ($pipxExe) { & $pipxExe @args } else { & $pipxPy -m pipx @args } }
        $byPipx = $false; $pipxBin = $null
        $pipxList = @()
        if ($pipxExe -or $pipxPy) { $pipxList = @(Invoke-Pipx list --short 2>$null) }
        if ($pipxList -match '^scavengr ') {
            $byPipx = $true
            $pipxBin = (@(Invoke-Pipx environment --value PIPX_BIN_DIR 2>$null) | Select-Object -Last 1)
        }

        # Lanzadores de pip: los del PATH que no son de uv ni de pipx
        $pipRemove = @(); $pipManual = @()
        $launchers = @(Get-Command scavengr -CommandType Application -All -ErrorAction SilentlyContinue |
            ForEach-Object { $_.Source } | Select-Object -Unique)
        foreach ($launcher in $launchers) {
            $dir = Split-Path $launcher
            if (($byUv -and $uvBin -and (Test-SameDir $dir $uvBin)) -or ($byPipx -and $pipxBin -and (Test-SameDir $dir $pipxBin))) { continue }
            $owner = $null
            if (Test-Path (Join-Path $dir 'python.exe')) { $owner = @{ Exe = (Join-Path $dir 'python.exe'); Args = @() } }
            elseif (Test-Path (Join-Path (Split-Path $dir) 'python.exe')) { $owner = @{ Exe = (Join-Path (Split-Path $dir) 'python.exe'); Args = @() } }
            elseif ($dir -match '\\Python\\Python(\d)(\d+)\\Scripts$') { $owner = @{ Exe = 'py'; Args = @("-$($Matches[1]).$($Matches[2])") } }
            if ($owner) { $pipRemove += , @{ Launcher = $launcher; Owner = $owner } }
            else { $pipManual += $launcher }
        }

        $nCache = (Get-CacheEntry $cacheDir).Count
        $nLegacy = (Get-CacheEntry $legacyDir).Count
        $hasWelcome = Test-Path -LiteralPath $welcome -PathType Leaf

        if ($byUv) { Say '  Instalado con uv' }
        if ($byPipx) { Say '  Instalado con pipx' }
        foreach ($item in $pipRemove) { Say ('  Instalado con pip: {0}' -f $item.Launcher) }
        foreach ($launcher in $pipManual) { Say ((T '  Instalado (no s\u00e9 c\u00f3mo): {0}') -f $launcher) }
        if (Test-Path -LiteralPath $cacheDir -PathType Container) { Say ((T '  Cach\u00e9: {0} ({1})') -f $cacheDir, (Format-Entry $nCache)) }
        if ($nLegacy -gt 0) { Say ((T '  Cach\u00e9 de versiones anteriores: {0} ({1})') -f $legacyDir, (Format-Entry $nLegacy)) }
        if ($hasWelcome) { Say ((T '  Configuraci\u00f3n: {0}') -f $configDir) }

        if (-not ($byUv -or $byPipx -or $pipRemove.Count -or $pipManual.Count -or $nCache -or $nLegacy -or $hasWelcome)) {
            Say (T '  No encontr\u00e9 nada de Scavengr en este equipo.')
            return 0
        }

        Title 'Plan'
        $counter = @{ n = 0 }
        function Plan([string]$Text) { $counter.n++; Say "  $($counter.n). $Text" }
        if ($byUv) { Plan 'Quitar Scavengr: uv tool uninstall scavengr' }
        if ($byPipx) { Plan 'Quitar Scavengr: pipx uninstall scavengr' }
        foreach ($item in $pipRemove) {
            Plan ('Quitar {0}: {1} -m pip uninstall -y scavengr' -f $item.Launcher, (($item.Owner.Exe, ($item.Owner.Args -join ' ')) -join ' ').Trim())
        }
        if ($nCache) { Plan ((T 'Borrar la cach\u00e9 de metadatos ({0}, la estructura de tus bases que guard\u00f3 extract --cache): {1}') -f (Format-Entry $nCache), $cacheDir) }
        if ($nLegacy) { Plan ((T 'Borrar la cach\u00e9 de versiones anteriores ({0}): {1}') -f (Format-Entry $nLegacy), $legacyDir) }
        if ($hasWelcome) { Plan ((T 'Borrar la marca de la bienvenida: {0}') -f $welcome) }
        foreach ($launcher in $pipManual) {
            Warn ((T 'No s\u00e9 c\u00f3mo se instal\u00f3 {0}: b\u00f3rralo a mano o con el Python que lo instal\u00f3 (python -m pip uninstall scavengr).') -f $launcher)
        }
        Title 'No se tocan'
        $globalEnv = Join-Path $HOME '.scavengr.env'
        if (Test-Path -LiteralPath $globalEnv) { Say ((T '  {0} y los .env de tus proyectos: tienen tus credenciales; b\u00f3rralos t\u00fa si ya no los usas.') -f $globalEnv) }
        else { Say (T '  Los .env de tus proyectos: tienen tus credenciales; b\u00f3rralos t\u00fa si ya no los usas.') }
        Say '  Los archivos que generaste (DBML, diccionarios, informes).'
        Say '  La carpeta de comandos en el PATH: la comparten uv, pipx y otros programas.'
        if ($uvExe -or $pipxExe -or $pipxPy) { Say '  uv y pipx: puede que otros programas los usen.' }

        if ($DryRun) {
            Say ''
            Say (T 'Modo de prueba (-DryRun): no se cambi\u00f3 nada.')
            return 0
        }
        if (CanAsk) {
            Say ''
            if (-not (YesNo (T '\u00bfSigo con el plan?'))) { Say (T 'Cancelado; no se cambi\u00f3 nada.'); return 1 }
        }
        elseif (-not $Yes) {
            Fail 'Sin una terminal no puedo preguntar. Usa -Yes para aceptar el plan.'
        }

        Title 'Desinstalando'
        $failed = @()
        if ($byUv) {
            & $uvExe tool uninstall scavengr | Out-Host
            if ($LASTEXITCODE -ne 0) { $failed += 'uv tool uninstall scavengr' }
        }
        if ($byPipx) {
            Invoke-Pipx uninstall scavengr | Out-Host
            if ($LASTEXITCODE -ne 0) { $failed += 'pipx uninstall scavengr' }
        }
        foreach ($item in $pipRemove) {
            $ownerArgs = @($item.Owner.Args) + @('-m', 'pip', 'uninstall', '-y', 'scavengr')
            & $item.Owner.Exe @ownerArgs | Out-Host
            if ($LASTEXITCODE -ne 0) { $failed += ('{0} -m pip uninstall scavengr' -f $item.Owner.Exe) }
        }
        foreach ($dir in @($cacheDir, $legacyDir)) {
            $entries = Get-CacheEntry $dir
            if ($entries.Count -eq 0) { continue }
            try {
                $entries | Remove-Item -Force -ErrorAction Stop
                if (Remove-IfEmpty $dir) { Say ('Borrada: {0}' -f $dir) }
                else { Say ((T 'Borradas las entradas de la cach\u00e9; {0} no est\u00e1 vac\u00eda (tiene archivos que no son de Scavengr) y se queda.') -f $dir) }
            }
            catch { $failed += ((T 'borrar la cach\u00e9 de {0}') -f $dir) }
        }
        if ($cacheDir -eq $cacheDefault) { [void](Remove-IfEmpty (Split-Path $cacheDefault)) }
        if ($hasWelcome) {
            try {
                Remove-Item -LiteralPath $welcome -Force -ErrorAction Stop
                if (-not (Remove-IfEmpty $configDir)) { Say ((T '{0} no est\u00e1 vac\u00eda y se queda.') -f $configDir) }
            }
            catch { $failed += ('borrar {0}' -f $welcome) }
        }

        if ($failed.Count -gt 0) {
            Fail ((T 'Qued\u00f3 sin hacer (el detalle est\u00e1 arriba): {0}') -f ($failed -join '; '))
        }
        Title 'Listo'
        Say (T 'Scavengr se desinstal\u00f3. Abre una terminal nueva para que el comando scavengr deje de aparecer.')
        return 0
    }

    # --- 2. Revision (sin cambiar nada) ----------------------------------------
    Title (T 'Revisi\u00f3n del equipo')

    $probe = 'import sys; print(sys.executable) if sys.version_info >= (3, 11) else sys.exit(1)'
    $py = $null
    if ($Python) {
        if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) { Fail "No existe el Python indicado: $Python" }
        $out = & $Python -c $probe 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { Fail "$Python no es Python 3.11 o superior." }
        $py = ($out | Select-Object -Last 1).Trim()
    }
    else {
        foreach ($candidate in @('py', 'python', 'python3')) {
            if (-not (Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue)) { continue }
            if ($candidate -eq 'py') { $out = & py -3 -c $probe 2>$null } else { $out = & $candidate -c $probe 2>$null }
            if ($LASTEXITCODE -eq 0 -and $out) { $py = ($out | Select-Object -Last 1).Trim(); break }
        }
    }
    if (-not $py) {
        Fail (T 'Scavengr necesita Python 3.11 o superior y no lo encontr\u00e9. Inst\u00e1lalo desde https://www.python.org/downloads/ (o con winget install Python.Python.3.13) y vuelve a ejecutar el instalador. Con otro Python: -Python RUTA.')
    }
    $pyVersion = (& $py -c 'import platform; print(platform.python_version())').Trim()
    Say "  Python:  $pyVersion ($py)"

    $tool = $null
    $uv = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($uv) {
        $uv = $uv.Source
        $tool = 'uv'
        Say "  uv:      $((& $uv --version 2>$null) -join ' ')"
    }
    $pipxCmd = Get-Command pipx -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $pipxMode = $null
    if ($pipxCmd) { $pipxMode = 'command' }
    else {
        & $py -m pipx --version *> $null
        if ($LASTEXITCODE -eq 0) { $pipxMode = 'module' }
    }
    # Lo que escribe un programa nativo dentro de una funcion es parte de lo que la
    # funcion devuelve: la salida que se debe ver va a Out-Host
    function Pipx {
        if ($pipxMode -eq 'command') { & $pipxCmd.Source @args } else { & $py -m pipx @args }
    }
    if ($pipxMode) {
        Say "  pipx:    $((Pipx --version 2>$null) -join ' ')"
        if (-not $tool) { $tool = 'pipx' }
    }
    if (-not $tool) {
        Say (T '  uv:      no est\u00e1')
        Say (T '  pipx:    no est\u00e1 (el plan propone instalarlo para tu usuario)')
        $tool = 'pipx-new'
    }

    # La version que se va a instalar
    if (-not $From) {
        $latest = & $py -c "import json, sys, urllib.request; print(json.load(urllib.request.urlopen(sys.argv[1], timeout=20))['info']['version'])" $PypiUrl 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $latest) {
            Fail ((T 'No pude consultar la versi\u00f3n publicada en PyPI ({0}). Revisa la conexi\u00f3n, o instala desde el c\u00f3digo con -From git+{1}') -f $PypiUrl, $RepoUrl)
        }
        $latest = ($latest | Select-Object -Last 1).Trim()
        & $py -c "import re, sys; t = lambda v: tuple(int(x) for x in re.match(r'\d+(?:\.\d+)*', v).group(0).split('.')); sys.exit(0 if t(sys.argv[1]) >= t(sys.argv[2]) else 1)" $latest $MinVersion
        if ($LASTEXITCODE -ne 0) {
            Fail ((T 'La versi\u00f3n publicada en PyPI es la {0}, anterior a la {1} que instala este script (la {0} tiene fallos que la {1} corrige). Mientras se publica, instala desde el c\u00f3digo: -From git+{2}') -f $latest, $MinVersion, $RepoUrl)
        }
        Say ((T '  Versi\u00f3n: {0} (PyPI)') -f $latest)
    }
    else {
        Say "  Origen:  $From"
    }

    # Carpeta donde quedara el comando
    $binDir = Join-Path $HOME '.local\bin'
    if ($tool -eq 'uv') {
        $dir = & $uv tool dir --bin 2>$null
        if ($LASTEXITCODE -eq 0 -and $dir) { $binDir = ($dir | Select-Object -Last 1).Trim() }
    }
    elseif ($tool -eq 'pipx') {
        $dir = Pipx environment --value PIPX_BIN_DIR 2>$null
        if ($LASTEXITCODE -eq 0 -and $dir) { $binDir = ($dir | Select-Object -Last 1).Trim() }
    }

    # Instalaciones anteriores en el PATH
    $pipPrevious = @()
    $launchers = @(Get-Command scavengr -CommandType Application -All -ErrorAction SilentlyContinue |
        ForEach-Object { $_.Source } | Select-Object -Unique)
    if ($launchers.Count -eq 0) {
        Say '  Instalaciones anteriores: ninguna en el PATH'
    }
    else {
        Say '  Instalaciones anteriores en el PATH:'
        foreach ($launcher in $launchers) {
            $env:SCAVENGR_NO_WELCOME = '1'
            $version = (& $launcher --version 2>$null | Select-Object -First 1)
            Remove-Item Env:SCAVENGR_NO_WELCOME -ErrorAction SilentlyContinue
            if (-not $version) { $version = (T 'versi\u00f3n desconocida') }
            $dir = Split-Path $launcher
            $owner = $null
            if (Test-Path (Join-Path $dir 'python.exe')) { $owner = @{ Exe = (Join-Path $dir 'python.exe'); Args = @() } }
            elseif (Test-Path (Join-Path (Split-Path $dir) 'python.exe')) { $owner = @{ Exe = (Join-Path (Split-Path $dir) 'python.exe'); Args = @() } }
            elseif ($dir -match '\\Python\\Python(\d)(\d+)\\Scripts$') { $owner = @{ Exe = 'py'; Args = @("-$($Matches[1]).$($Matches[2])") } }
            if ($owner) {
                $kind = 'pip'
                $pipPrevious += , @{ Launcher = $launcher; Owner = $owner }
            }
            elseif (Test-SameDir $dir $binDir) { $kind = 'uv o pipx (se actualiza)' }
            else { $kind = (T 'no s\u00e9 c\u00f3mo se instal\u00f3') }
            Say "    - ${launcher}: $version, $kind"
        }
    }

    # --- 3. Preguntas ----------------------------------------------------------
    if (-not $EnginesSet) {
        if (CanAsk) {
            Title (T '\u00bfQu\u00e9 motores vas a usar?')
            Say '  1) PostgreSQL   2) MySQL/MariaDB   3) SQL Server   4) todos'
            $choice = Read-Host (T 'Escribe los n\u00fameros separados por coma (Enter = ninguno)')
            $Engines = @($choice -replace '4', 'all' -replace '1', 'postgres' -replace '2', 'mysql' -replace '3', 'mssql')
        }
        elseif (-not $Yes) {
            Fail 'Sin una terminal no puedo preguntar. Usa -Yes y -Engines (por ejemplo: -Engines postgres -Yes).'
        }
    }
    $selected = New-Object System.Collections.Generic.List[string]
    foreach ($item in (($Engines -join ',') -split '[,; ]+')) {
        switch -Regex ($item.ToLower()) {
            '^$' { break }
            '^(postgres|postgresql|pg)$' { $add = @('postgres'); break }
            '^(mysql|mariadb)$' { $add = @('mysql'); break }
            '^(mssql|sqlserver|sql-server)$' { $add = @('mssql'); break }
            '^(all|todos)$' { $add = @('postgres', 'mysql', 'mssql'); break }
            '^(none|ninguno)$' { $add = @(); break }
            default { Fail "Motor desconocido: $item (usa postgres, mysql, mssql, all o none)" }
        }
        if ($item) { foreach ($a in $add) { if (-not $selected.Contains($a)) { $selected.Add($a) } } }
    }
    $names = @{ postgres = 'PostgreSQL'; mysql = 'MySQL/MariaDB'; mssql = 'SQL Server' }

    $remove = @()
    $keep = @()
    foreach ($previous in $pipPrevious) {
        if ($RemovePrevious -or ((CanAsk) -and (YesNo ((T '\u00bfQuito la instalaci\u00f3n anterior {0}?') -f $previous.Launcher)))) {
            $remove += , $previous
        }
        else { $keep += , $previous }
    }

    # --- 4. Plan ---------------------------------------------------------------
    $extras = ($selected -join ',')
    if (-not $From) {
        $spec = if ($extras) { "scavengr[$extras]>=$MinVersion" } else { "scavengr>=$MinVersion" }
    }
    else {
        if ($From -match '^(git\+|[a-zA-Z][a-zA-Z0-9+.-]+://)' -and $From -notmatch '^[a-zA-Z]:[\\/]') { $source = $From }
        else {
            if (-not (Test-Path $From)) { Fail "No existe el origen indicado: $From" }
            $source = ([System.Uri](Resolve-Path $From).ProviderPath).AbsoluteUri
        }
        $spec = if ($extras) { "scavengr[$extras] @ $source" } else { "scavengr @ $source" }
    }

    Title 'Plan'
    # Contador local: con irm | iex, el ambito script: es la sesion de quien lo ejecuta
    $counter = @{ n = 0 }
    function Plan([string]$Text) { $counter.n++; Say "  $($counter.n). $Text" }
    if ($tool -eq 'pipx-new') { Plan "Instalar pipx para tu usuario: $py -m pip install --user pipx" }
    foreach ($previous in $remove) {
        Plan ((T 'Quitar la instalaci\u00f3n anterior: {0} -m pip uninstall -y scavengr') -f (($previous.Owner.Exe, ($previous.Owner.Args -join ' ')) -join ' ').Trim())
    }
    if ($tool -eq 'uv') { Plan "Instalar Scavengr con uv: uv tool install --force --python $py `"$spec`"" }
    else { Plan "Instalar Scavengr con pipx: pipx install --force --python $py `"$spec`"" }
    if ($selected.Count -gt 0) { Say "     Drivers: $(($selected | ForEach-Object { $names[$_] }) -join ', ')" }
    else { Say (T '     Sin drivers de base de datos (podr\u00e1s agregarlos despu\u00e9s)') }
    if (Test-Path (Join-Path $binDir 'scavengr.exe')) { Say "     Reemplaza el comando $(Join-Path $binDir 'scavengr.exe')" }
    $addPath = -not (Test-InPath $binDir)
    if ($addPath) {
        if (-not $NoModifyPath) {
            if ($tool -eq 'uv') { Plan "Agregar $binDir al PATH de tu usuario: uv tool update-shell" }
            else { Plan "Agregar $binDir al PATH de tu usuario: pipx ensurepath" }
        }
        else { Say ((T '     {0} no est\u00e1 en el PATH y no se agregar\u00e1 (-NoModifyPath)') -f $binDir) }
    }
    Plan (T 'Mostrar el diagn\u00f3stico: scavengr info')
    foreach ($previous in $keep) {
        Warn ((T 'Se queda la instalaci\u00f3n anterior {0}. Para quitarla: {1} -m pip uninstall scavengr') -f $previous.Launcher, (($previous.Owner.Exe, ($previous.Owner.Args -join ' ')) -join ' ').Trim())
    }

    if ($DryRun) {
        Say ''
        Say (T 'Modo de prueba (-DryRun): no se cambi\u00f3 nada.')
        return 0
    }
    if (CanAsk) {
        Say ''
        if (-not (YesNo (T '\u00bfSigo con el plan?'))) { Say (T 'Cancelado; no se cambi\u00f3 nada.'); return 1 }
    }

    # --- 5. Instalacion --------------------------------------------------------
    Title 'Instalando'
    if ($tool -eq 'pipx-new') {
        & $py -m pip install --user pipx | Out-Host
        if ($LASTEXITCODE -ne 0) {
            Fail (T 'No pude instalar pipx con pip. Inst\u00e1lalo a mano (py -m pip install --user pipx) o instala uv (https://docs.astral.sh/uv/) y vuelve a ejecutar el instalador.')
        }
        $pipxMode = 'module'
        $dir = Pipx environment --value PIPX_BIN_DIR 2>$null
        if ($LASTEXITCODE -eq 0 -and $dir) { $binDir = ($dir | Select-Object -Last 1).Trim() }
    }
    foreach ($previous in $remove) {
        $ownerArgs = @($previous.Owner.Args) + @('-m', 'pip', 'uninstall', '-y', 'scavengr')
        & $previous.Owner.Exe @ownerArgs | Out-Host
        if ($LASTEXITCODE -ne 0) { Warn ('No pude quitar {0}; sigue en el PATH.' -f $previous.Launcher) }
    }
    if ($tool -eq 'uv') {
        & $uv tool install --force --python $py $spec | Out-Host
        if ($LASTEXITCODE -ne 0) { Fail (T 'uv no pudo instalar Scavengr (el detalle est\u00e1 arriba).') }
    }
    else {
        Pipx install --force --python $py $spec | Out-Host
        if ($LASTEXITCODE -ne 0) { Fail (T 'pipx no pudo instalar Scavengr (el detalle est\u00e1 arriba).') }
    }
    if ($addPath -and -not $NoModifyPath) {
        if ($tool -eq 'uv') { & $uv tool update-shell | Out-Host } else { Pipx ensurepath | Out-Host }
        if ($LASTEXITCODE -ne 0) { Warn ((T 'No pude agregar {0} al PATH; agr\u00e9galo a mano.') -f $binDir) }
    }

    # --- 6. Comprobaciones -----------------------------------------------------
    if ($selected.Contains('mssql')) {
        $odbc = Get-ItemProperty 'HKLM:\SOFTWARE\ODBC\ODBCINST.INI\ODBC Drivers' -ErrorAction SilentlyContinue
        $drivers = @()
        if ($odbc) { $drivers = @($odbc.PSObject.Properties.Name | Where-Object { $_ -match '^ODBC Driver \d+ for SQL Server$' }) }
        if ($drivers.Count -eq 0) {
            Warn ((T 'SQL Server necesita un driver ODBC de Microsoft y no encontr\u00e9 ninguno moderno (el driver "SQL Server" de Windows es antiguo). Instala el ODBC Driver 18 ({0}) y define DB_DRIVER="ODBC Driver 18 for SQL Server".') -f $OdbcUrl)
        }
    }

    Title 'Listo'
    $exe = Join-Path $binDir 'scavengr.exe'
    if (Test-Path $exe) {
        # Con el PATH que tendra una terminal nueva, si el plan agrego la carpeta
        $oldPath = $env:Path
        if ($addPath -and -not $NoModifyPath) { $env:Path = "$binDir;$env:Path" }
        $env:SCAVENGR_NO_WELCOME = '1'
        & $exe info | Out-Host
        if ($LASTEXITCODE -ne 0) { Warn (T 'scavengr info termin\u00f3 con error (el detalle est\u00e1 arriba).') }
        Remove-Item Env:SCAVENGR_NO_WELCOME -ErrorAction SilentlyContinue
        $env:Path = $oldPath
    }
    else {
        Warn ((T 'No encontr\u00e9 el comando en {0}; revisa la salida de la instalaci\u00f3n.') -f $exe)
    }
    Say ''
    if ($addPath) {
        Say ((T 'Abre una terminal nueva para que el comando scavengr est\u00e9 en el PATH (o agrega {0}).') -f $binDir)
    }
    Say 'Primeros pasos: scavengr init, luego scavengr extract -o esquema.dbml'
    Say ((T 'Documentaci\u00f3n: {0}') -f $DocsUrl)
    return 0
}

if ($Help) {
    if ($MyInvocation.MyCommand.Path) { Get-Help $MyInvocation.MyCommand.Path -Detailed }
    else { Write-Host 'Opciones: -Engines LISTA -Yes -DryRun -From ORIGEN -Python RUTA -RemovePrevious -NoModifyPath -Uninstall' }
    return
}

$code = 1
# Con la salida redirigida (CI, un log), en UTF-8; si no, las tildes salen en la pagina de
# codigos de la consola. Se restaura al terminar
$previousEncoding = [Console]::OutputEncoding
try {
    if ([Console]::IsOutputRedirected -or [Console]::IsErrorRedirected) {
        [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    }
    $code = [int](Install-Scavengr -Engines $Engines -EnginesSet ($null -ne $Engines) -Yes $Yes.IsPresent `
        -DryRun $DryRun.IsPresent -From $From -Python $Python -RemovePrevious $RemovePrevious.IsPresent `
        -NoModifyPath $NoModifyPath.IsPresent -Uninstall $Uninstall.IsPresent | Select-Object -Last 1)
}
catch {
    if ("$_" -ne 'scavengr-install-stop') { [Console]::Error.WriteLine("Error: $_") }
    $code = 1
}
finally {
    [Console]::OutputEncoding = $previousEncoding
}
# Como archivo (-File), el codigo de salida; con irm | iex, nunca cerrar la ventana de quien lo ejecuta
if ($MyInvocation.MyCommand.Path) { exit $code }
