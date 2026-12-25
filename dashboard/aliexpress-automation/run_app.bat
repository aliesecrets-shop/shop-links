@echo off
title AliExpress Affiliate Automation
echo ============================================================
echo    AliExpress Affiliate Automation - Starting Up...
echo ============================================================
echo.

REM --- Navigate to the script's own directory ---
cd /d "%~dp0"

REM --- Ensure setup is complete ---
if not exist "venv" (
    echo [!] venv not found. Running setup_project.py...
    python setup_project.py
)

REM --- Activate and Run ---
echo Launching dashboard...
call venv\Scripts\activate.bat
python app_main.py

echo ============================================================
echo    All set! Launching dashboard at http://localhost:8000
echo ============================================================
echo.
echo    Press Ctrl+C to stop the server.
echo.

python app_main.py

pause
