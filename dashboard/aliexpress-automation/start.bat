@echo off
title AliExpress Affiliate Automation
echo.
echo ============================================================
echo    AliExpress Affiliate Automation - Starting...
echo ============================================================
echo.

REM --- Navigate to the script's own directory ---
cd /d "%~dp0"

REM --- Check if venv exists ---
if not exist "venv\Scripts\activate.bat" (
    echo ERROR: Virtual environment not found!
    echo Please run setup.bat first to install dependencies.
    echo.
    pause
    exit /b 1
)

REM --- Activate the virtual environment ---
call venv\Scripts\activate.bat

echo    Dashboard: http://localhost:8000
echo    Press Ctrl+C to stop the server.
echo.
echo ============================================================
echo.

python app_main.py

pause
