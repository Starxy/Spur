[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'
$origin = "http://127.0.0.1:$Port/"
if ($Stop) {
    $directory = Join-Path $env:LOCALAPPDATA 'Spur'
    [System.IO.Directory]::CreateDirectory($directory) | Out-Null
    [System.IO.File]::WriteAllText((Join-Path $directory 'stop-r17'), '')
    Write-Host 'Requested a graceful shutdown of the local Spur workbench.'
    return
}

# A second launch must not replace the assets of a running workbench.
$listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
if ($listeners | Where-Object { $_.Port -eq $Port -and $_.Address.ToString() -in @('127.0.0.1', '0.0.0.0') }) {
    Write-Host "Port $Port is already in use. If Spur is running, open $origin"
    Write-Host 'To rebuild the workbench, first run .\Start-Spur.ps1 -Stop and wait for shutdown.'
    return
}

Push-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
try {
    if (-not (Test-Path -LiteralPath 'node_modules/.bin/vite.cmd')) {
        npm.cmd ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    npm.cmd run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Push-Location -LiteralPath (Join-Path $PSScriptRoot 'backend')
try {
    Write-Host "Open $origin after startup. Run .\Start-Spur.ps1 -Stop in the repository root to stop."
    uv run --isolated --frozen --no-dev --python 3.12 python scripts/workbench.py --port $Port
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
