@echo off
title Ali Secrets Affiliate Autopilot
echo.
echo ============================================================
echo    Ali Secrets Affiliate Autopilot - Starting...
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

echo    Dashboard: http://127.0.0.1:8000
echo    Press Ctrl+C to stop the server.
echo.
echo ============================================================
echo.

call venv\Scripts\activate.bat
python -m autopilot

pause
