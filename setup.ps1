$ErrorActionPreference = 'Stop'
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot '.cache/uv'
$env:npm_config_cache = Join-Path $PSScriptRoot '.cache/npm'
$env:NEXT_TELEMETRY_DISABLED = '1'

Push-Location (Join-Path $PSScriptRoot 'backend')
try {
    uv sync --locked --python 3.13 --no-python-downloads
    if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
    & .\.venv\Scripts\python.exe -m gatewatch.install_models
    if ($LASTEXITCODE -ne 0) { throw 'Local model setup failed.' }
} finally {
    Pop-Location
}

Push-Location (Join-Path $PSScriptRoot 'frontend')
try {
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
} finally {
    Pop-Location
}

Write-Host 'Setup complete. Run .\start.ps1 to start Gatewatch.'
