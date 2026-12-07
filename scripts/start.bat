@echo off
setlocal
cd /d "%~dp0\.."

if not exist "backend\.venv\Scripts\python.exe" (
    echo [INFO] Virtual environment missing. Running install.bat first...
    call scripts\install.bat
)

if not exist "frontend\dist\index.html" (
    echo [INFO] Building frontend production bundle...
    pushd frontend
    call npm.cmd run build
    popd
)

if exist "desktop\node_modules\.bin\electron.cmd" (
    echo [START] Launching ARGON AGENT Desktop...
    pushd desktop
    call npm.cmd start
    popd
) else (
    echo [START] Launching ARGON AGENT Web/Backend mode on http://127.0.0.1:8765 ...
    start "" "http://127.0.0.1:8765"
    backend\.venv\Scripts\python.exe backend\main.py
)
