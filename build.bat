@echo off
setlocal
cd /d "%~dp0"

set "BUNDLER=%~1"
if "%BUNDLER%"=="" set "BUNDLER=nuitka"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_exe.ps1" -Bundler "%BUNDLER%"
set "EXIT_CODE=%ERRORLEVEL%"

if %EXIT_CODE% EQU 0 (
    echo.
    echo [OK] Build hoan tat: dist\SWFTools-GIF2SWF.exe
) else (
    echo.
    echo [FAIL] Build that bai ^(ma loi %EXIT_CODE%^).
)

echo %CMDCMDLINE% >nul
exit /b %EXIT_CODE%
