@echo off
setlocal enabledelayedexpansion
echo ============================================
echo   ARGON AGENT - Clean Installation Script
echo ============================================
cd /d "%~dp0\.."

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.11+ not found in PATH.
    echo Please install Python 3.11+ from https://www.python.org/downloads/
    pause
    exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js not found in PATH.
    echo Please install Node.js LTS from https://nodejs.org/
    pause
    exit /b 1
)

if not exist ".env" (
    if exist "config\.env.example" (
        copy "config\.env.example" ".env" >nul
        echo [OK] Created .env from config\.env.example
    )
)

echo [1/4] Setting up Python virtual environment...
if not exist "backend\.venv\Scripts\python.exe" (
    python -m venv backend\.venv
)
call backend\.venv\Scripts\pip.exe install --upgrade pip
call backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install Python dependencies.
    pause
    exit /b 1
)

echo [2/4] Installing Frontend dependencies...
pushd frontend
call npm.cmd install
if errorlevel 1 (
    popd
    echo [ERROR] Frontend npm install failed.
    pause
    exit /b 1
)
call npm.cmd run build
popd

echo [3/4] Installing Desktop (Electron) dependencies...
pushd desktop
call npm.cmd install
popd

echo [4/4] Checking Ollama installation...
where ollama >nul 2>&1
if errorlevel 1 (
    if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
        echo [OK] Ollama found in LocalAppData.
    ) else (
        echo [WARN] Ollama is not installed. Run scripts\setup_ollama.bat to install local AI support.
    )
) else (
    echo [OK] Ollama CLI detected.
)

echo.
echo [DONE] ARGON AGENT installation complete!
echo Run scripts\start.bat to launch ARGON AGENT.
pause
