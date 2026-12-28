[CmdletBinding(DefaultParameterSetName = "Run")]
param(
    [Parameter(ParameterSetName = "Run")][ValidateRange(1024, 65535)][int]$Port = 8865,
    [Parameter(ParameterSetName = "Run")][switch]$Background,
    [Parameter(ParameterSetName = "Run")][switch]$SkipBuild,
    [Parameter(Mandatory, ParameterSetName = "Stop")][switch]$Stop,
    [Parameter(Mandatory, ParameterSetName = "Status")][switch]$Status,
    [Parameter(Mandatory, ParameterSetName = "Login")][switch]$Login,
    [Parameter(Mandatory, ParameterSetName = "Check")][switch]$Check
)
$ErrorActionPreference = "Stop"
$backend = Join-Path $PSScriptRoot "backend"
$frontend = Join-Path $PSScriptRoot "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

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
            $source = (Get-FileHash -LiteralPath "package-lock.json").Hash
            $stamp = Join-Path $frontend "node_modules\.spur-lock"
            if (!(Test-Path -LiteralPath $stamp) -or (Get-Content -LiteralPath $stamp -Raw).Trim() -ne $source) {
                & npm.cmd ci --no-audit --no-fund
                if ($LASTEXITCODE -ne 0) { throw "V2 UI setup failed." }
                Set-Content -LiteralPath $stamp -Value $source
            }
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { throw "V2 build failed." }
        } finally { Pop-Location }
    }
    if ($Background) {
        $dir = Join-Path $env:LOCALAPPDATA "SpurV2"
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
