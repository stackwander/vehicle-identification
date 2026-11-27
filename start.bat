@echo off
setlocal

where.exe uv.exe >nul 2>nul
if errorlevel 1 (
    echo Gatewatch requires uv on PATH. 1>&2
    exit /b 1
)

if not defined UV_CACHE_DIR set "UV_CACHE_DIR=%~dp0.cache\uv"
pushd "%~dp0backend" || exit /b 1
uv.exe run --locked --python 3.13 --no-python-downloads python -m gatewatch.launcher %*
set "GATEWATCH_EXIT=%ERRORLEVEL%"
popd
exit /b %GATEWATCH_EXIT%
