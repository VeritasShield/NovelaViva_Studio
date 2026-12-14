@echo off
setlocal
chcp 65001 >nul
echo ==================================================================
echo   NovelaViva Studio - Instalador de Acceso Directo (Windows)
echo ==================================================================
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0crear_acceso_directo_windows.ps1"
if errorlevel 1 (
    echo.
    echo [ERROR] No se pudo crear el acceso directo en el Escritorio.
    echo Verifica que hayas creado .venv e instalado requirements.txt.
    if /I not "%~1"=="--no-pause" pause
    exit /b 1
)

echo.
echo [OK] Acceso directo "NovelaViva Studio" creado/actualizado en el Escritorio.
if /I not "%~1"=="--no-pause" pause
exit /b 0
