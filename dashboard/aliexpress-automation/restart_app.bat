@echo off
setlocal
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do set PID=%%a
if defined PID (
    echo Stopping existing server on port 8000 (PID %PID%)...
    taskkill /F /PID %PID%
    timeout /t 2 /nobreak >nul
)
start "Ali Secrets Autopilot" "%~dp0start.bat"
timeout /t 5 /nobreak >nul
start http://127.0.0.1:8000
