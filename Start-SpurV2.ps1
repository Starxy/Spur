[CmdletBinding(DefaultParameterSetName = "Desktop")]
param(
    [switch]$Isolated,
    [Parameter(ParameterSetName = "Desktop")][switch]$Rebuild,
    [Parameter(ParameterSetName = "Web")][switch]$Web,
    [Parameter(ParameterSetName = "Web")][ValidateRange(1024, 65535)][int]$Port = 8865,
    [Parameter(ParameterSetName = "Web")][Parameter(ParameterSetName = "Desktop")][switch]$Background,
    [Parameter(ParameterSetName = "Web")][switch]$SkipBuild,
    [Parameter(Mandatory, ParameterSetName = "Stop")][switch]$Stop,
    [Parameter(Mandatory, ParameterSetName = "Status")][switch]$Status,
    [Parameter(Mandatory, ParameterSetName = "Login")][switch]$Login,
    [Parameter(Mandatory, ParameterSetName = "Check")][switch]$Check
)
$ErrorActionPreference = "Stop"
$backend = Join-Path $PSScriptRoot "backend"
$frontend = Join-Path $PSScriptRoot "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$desktop = Join-Path $PSScriptRoot "desktop"
$release = Join-Path $desktop "release"
$manifest = Join-Path $desktop "package.json"
if (Test-Path -LiteralPath $manifest) {
    $version = (Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json).version
    if ($version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid desktop version." }
    $release = Join-Path $release $version
}
$package = Join-Path $release "Spur-win32-x64"
$executable = Join-Path $package "Spur.exe"
$runtime = Join-Path $package "resources\service\python.exe"

$oldWorkspace = $env:SPUR_WORKSPACE
try {
if ($Isolated) { $env:SPUR_WORKSPACE = Join-Path $PSScriptRoot "local\workbench" }
$dataRoot = if ($env:SPUR_WORKSPACE) { $env:SPUR_WORKSPACE } else { Join-Path $env:LOCALAPPDATA "SpurV2" }

function Initialize-SpurPackages([string]$Directory) {
    $source = (Get-FileHash -LiteralPath (Join-Path $Directory "package-lock.json")).Hash
    $stamp = Join-Path $Directory "node_modules\.spur-lock"
    if (!(Test-Path -LiteralPath $stamp) -or (Get-Content -LiteralPath $stamp -Raw).Trim() -ne $source) {
        & npm.cmd --prefix $Directory ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "Unable to install packages in $Directory." }
        Set-Content -LiteralPath $stamp -Value $source
    }
}

if ($PSCmdlet.ParameterSetName -eq "Desktop") {
    if ($Rebuild -or !(Test-Path -LiteralPath $executable) -or !(Test-Path -LiteralPath $runtime)) {
        & uv python install 3.12 --no-bin
        if ($LASTEXITCODE -ne 0) { throw "Python 3.12 setup failed." }
        Initialize-SpurPackages $frontend
        Initialize-SpurPackages $desktop
        & npm.cmd --prefix $desktop run package
        if ($LASTEXITCODE -ne 0) { throw "Spur desktop build failed." }
    }
    if ($Background) {
        Start-Process -FilePath $executable -WorkingDirectory $package -WindowStyle Hidden -ArgumentList "--background"
    } else {
        Start-Process -FilePath $executable -WorkingDirectory $package
    }
    return
}

if (($Status -or $Stop -or $Check -or $Login) -and (Test-Path -LiteralPath $runtime)) {
    $info = Join-Path $dataRoot "server.json"
    if ($Stop -and (Test-Path -LiteralPath $info) -and (Get-Content -LiteralPath $info -Raw | ConvertFrom-Json).desktop) {
        Start-Process -FilePath $executable -WorkingDirectory $package -WindowStyle Hidden -ArgumentList "--quit" -Wait
        return
    }
    & $runtime -I -B -X utf8 -m spur $PSCmdlet.ParameterSetName.ToLowerInvariant()
    if ($LASTEXITCODE -ne 0 -and !($Status -and $LASTEXITCODE -eq 3)) { throw "Spur command failed." }
    return
}

# No global PATH, CODEX_HOME or service changes. Only V2's own instance file can stop it.
Push-Location -LiteralPath $backend
try {
    if (Test-Path -LiteralPath $python) {
        if ($Stop -or $Status) {
            & $python -X utf8 -m spur $PSCmdlet.ParameterSetName.ToLowerInvariant()
            if ($LASTEXITCODE -ne 0 -and !($Status -and $LASTEXITCODE -eq 3)) { throw "V2 status failed." }
            return
        }
        if (!$Check -and !$Login) {
            $state = & $python -X utf8 -m spur status
            if ($LASTEXITCODE -eq 0) { Write-Output $state; return }
            if ($LASTEXITCODE -ne 3) { throw "Unable to check the V2 service." }
        }
    } elseif ($Stop -or $Status) {
        Write-Output "Spur V2 is not installed."
        return
    }
    if (!(Test-Path -LiteralPath $python) -or (!$Login -and !$Check)) {
        & uv sync --frozen
        if ($LASTEXITCODE -ne 0) { throw "V2 Python setup failed." }
    }
    if ($Check -or $Login) {
        & $python -X utf8 -m spur $PSCmdlet.ParameterSetName.ToLowerInvariant()
        if ($LASTEXITCODE -ne 0) { throw "V2 runtime connection failed." }
        return
    }
    if (!$SkipBuild) {
        Push-Location -LiteralPath $frontend
        try {
            Initialize-SpurPackages $frontend
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { throw "V2 build failed." }
        } finally { Pop-Location }
    }
    if ($Background) {
        $dir = $dataRoot
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $server = Start-Process -WindowStyle Hidden -FilePath $python -WorkingDirectory $backend -PassThru `
            -ArgumentList @("-X","utf8","-m","spur","run","--port",$Port) `
            -RedirectStandardError (Join-Path $dir "server.log") -RedirectStandardOutput (Join-Path $dir "stdout.log")
        for ($i = 0; $i -lt 40; $i++) {
            Start-Sleep -Milliseconds 300
            if ($server.HasExited) { throw "V2 failed to start. See $dir\server.log" }
            if (Test-Path -LiteralPath (Join-Path $dir "server.json")) {
                & $python -X utf8 -m spur status
                if ($LASTEXITCODE -eq 0) { return }
                if ($LASTEXITCODE -ne 3) { throw "Unable to check V2." }
            }
        }
        throw "V2 startup timed out. See $dir\server.log"
    }
    & $python -X utf8 -m spur run --port $Port
    if ($LASTEXITCODE -ne 0) { throw "V2 exited with code $LASTEXITCODE." }
} finally { Pop-Location }
} finally { $env:SPUR_WORKSPACE = $oldWorkspace }
