@echo off
setlocal
echo ============================================
echo   ARGON AGENT - Ollama Setup Helper
echo ============================================

where ollama >nul 2>&1
if not errorlevel 1 (
    echo [OK] Ollama is already installed:
    ollama --version
    goto :check_model
)

if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    echo [OK] Ollama found at %LOCALAPPDATA%\Programs\Ollama\ollama.exe
    goto :check_model
)

echo [INFO] Ollama is not installed.
where winget >nul 2>&1
if not errorlevel 1 (
    echo [INFO] Attempting to install Ollama via winget...
    winget install --id Ollama.Ollama -e --accept-package-agreements --accept-source-agreements
) else (
    echo Please download Ollama manually from: https://ollama.com/download
    start "" "https://ollama.com/download"
)

:check_model
echo.
echo Tip: After starting Ollama, use the "AI Models" tab in ARGON AGENT
echo to run the Hardware Compatibility Wizard and download a suitable model
echo (e.g., qwen2.5:3b or qwen3:1.7b for 8GB RAM systems).
pause
