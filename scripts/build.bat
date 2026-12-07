@echo off
setlocal
cd /d "%~dp0\.."

echo ============================================
echo   ARGON AGENT - Portable Windows Build
echo ============================================

echo [1/3] Building React production bundle...
pushd frontend
call npm.cmd install
call npm.cmd run build
if errorlevel 1 (
    popd
    echo [ERROR] Frontend build failed.
    pause
    exit /b 1
)
popd

echo [2/3] Ensuring desktop dependencies...
pushd desktop
call npm.cmd install

echo [3/3] Packaging Electron Portable Windows distribution...
call npm.cmd run dist:win
if errorlevel 1 (
    popd
    echo [ERROR] Electron packaging failed.
    pause
    exit /b 1
)
popd

echo.
echo [DONE] Portable Windows build created in desktop\release\
pause
