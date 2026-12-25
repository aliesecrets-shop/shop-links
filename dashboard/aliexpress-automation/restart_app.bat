@echo off
setlocal
echo ============================================================
echo    AliExpress Affiliate Automation - Restarting...
echo ============================================================
echo.

REM --- Find the PID on port 8000 ---
echo [1/3] Checking for existing server on port 8000...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do (
    set PID=%%a
)

if defined PID (
    echo      Found existing server with PID %PID%. Terminating...
    taskkill /F /PID %PID%
    timeout /t 2 /nobreak >nul
) else (
    echo      No existing server found on port 8000.
)

echo.
echo [2/3] Starting the application...
echo.

REM --- Start the app in a new window ---
start cmd /k "call venv\Scripts\activate.bat && python app_main.py"

echo.
echo [3/3] Restart complete! Launching dashboard...
timeout /t 5 /nobreak >nul
start http://localhost:8000

echo.
echo Done. You can close this window.
pause
