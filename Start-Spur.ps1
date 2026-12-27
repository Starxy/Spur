[CmdletBinding(DefaultParameterSetName = 'Default')]
param(
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [Parameter(ParameterSetName = 'Demo')][switch]$Demo,
    [Parameter(ParameterSetName = 'Workspace')][ValidatePattern('^[a-z0-9][a-z0-9-]{0,23}$')][string]$Workspace,
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'
if ($Demo -and -not $PSBoundParameters.ContainsKey('Port')) { $Port = 8766 }
if ($Workspace) { $Workspace = $Workspace.ToLowerInvariant() }
$profileName = if ($Demo) { 'trials' } elseif ($Workspace) { "work-$Workspace" } else { 'r17' }
$mode = if ($Demo) { ' -Demo' } elseif ($Workspace) { " -Workspace $Workspace" } else { '' }
$origin = "http://127.0.0.1:$Port/"
if ($Demo) { $origin += '?study=scikg&trial=new' }
if ($Workspace) { $origin += '?new=study' }
if ($Stop) {
    $directory = Join-Path $env:LOCALAPPDATA 'Spur'
    [System.IO.Directory]::CreateDirectory($directory) | Out-Null
    [System.IO.File]::WriteAllText((Join-Path $directory "stop-$profileName"), '')
    Write-Host 'Requested a graceful shutdown of the local Spur workbench.'
    return
}

# A second launch must not replace the assets of a running workbench.
$listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
if ($listeners | Where-Object { $_.Port -eq $Port -and $_.Address.ToString() -in @('127.0.0.1', '0.0.0.0') }) {
    Write-Host "Port $Port is already in use. If Spur is running, open $origin"
    Write-Host "To rebuild the workbench, first run .\Start-Spur.ps1$mode -Stop and wait for shutdown."
    return
}

Push-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
$modelKeyOverride = $env:SPUR_MODEL_API_KEY
try {
    # Only the backend may inherit a model key supplied via the environment.
    $env:SPUR_MODEL_API_KEY = $null
    if (-not (Test-Path -LiteralPath 'node_modules/.bin/vite.cmd')) {
        npm.cmd ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    if ($Demo -or $Workspace) {
        npm.cmd run build -- --outDir "build/$profileName"
    } else {
        npm.cmd run build
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    $env:SPUR_MODEL_API_KEY = $modelKeyOverride
    $modelKeyOverride = $null
    Pop-Location
}

Push-Location -LiteralPath (Join-Path $PSScriptRoot 'backend')
try {
    Write-Host "Open $origin after startup. Run .\Start-Spur.ps1$mode -Stop in the repository root to stop."
    $options = @('--port', $Port)
    if ($Demo) { $options += '--demo' }
    if ($Workspace) { $options += @('--profile', $Workspace) }
    uv run --isolated --frozen --no-dev --python 3.12 python scripts/workbench.py @options
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
