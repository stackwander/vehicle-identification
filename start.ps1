[CmdletBinding()]
param([switch]$Dev)

$ErrorActionPreference = 'Stop'
$backend = Join-Path $PSScriptRoot 'backend'
$frontend = Join-Path $PSScriptRoot 'frontend'
$python = Join-Path $backend '.venv/Scripts/python.exe'
$node = (Get-Command node.exe).Source
$next = 'node_modules/next/dist/bin/next'
$mode = if ($Dev) { 'dev' } else { 'start' }

if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath (Join-Path $frontend $next))) {
    throw 'Run .\setup.ps1 to install the demo.'
}
if (!$Dev -and !(Test-Path -LiteralPath (Join-Path $frontend '.next/BUILD_ID'))) {
    throw 'Run .\setup.ps1 to build the dashboard.'
}

$env:NEXT_TELEMETRY_DISABLED = '1'
$env:PYTHONUNBUFFERED = '1'
$logs = (New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot '.cache/logs') -Force).FullName
$apiProcess = $null
$webProcess = $null
try {
    $apiProcess = Start-Process -FilePath $python -ArgumentList @('-m', 'uvicorn', 'gatewatch.api:app', '--host', '127.0.0.1', '--port', '8000') `
        -WorkingDirectory $backend -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logs 'backend.log') -RedirectStandardError (Join-Path $logs 'backend-error.log')
    $webProcess = Start-Process -FilePath $node -ArgumentList @($next, $mode, '--hostname', '127.0.0.1', '--port', '3000') `
        -WorkingDirectory $frontend -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logs 'frontend.log') -RedirectStandardError (Join-Path $logs 'frontend-error.log')
    Write-Host 'Open http://127.0.0.1:3000 in your browser. Press Ctrl+C here to stop Gatewatch.'
    Write-Host "Logs are in $logs"
    while (!$apiProcess.HasExited -and !$webProcess.HasExited) {
        Start-Sleep -Milliseconds 700
    }
    throw "A Gatewatch process exited. Check the logs in $logs"
} finally {
    if ($webProcess -and !$webProcess.HasExited) { Stop-Process -Id $webProcess.Id }
    if ($apiProcess -and !$apiProcess.HasExited) { Stop-Process -Id $apiProcess.Id }
}
