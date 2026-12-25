@echo off
title Ali Secrets Autopilot - Setup
echo.
echo ============================================================
echo    Ali Secrets Autopilot - First-Time Setup
echo ============================================================
echo.

REM --- Navigate to the script's own directory ---
cd /d "%~dp0"

REM --- Check Python is installed ---
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not on PATH.
    echo Please install Python 3.11+ from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

echo [1/5] Checking Python version...
python --version
echo.

REM --- Create virtual environment if it doesn't exist ---
if not exist "venv" (
    echo [2/5] Creating Python virtual environment...
    python -m venv venv
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment.
        echo Make sure Python 3.11+ is installed and the 'venv' module is available.
        pause
        exit /b 1
    )
    echo       Virtual environment created successfully.
) else (
    echo [2/5] Virtual environment already exists.
)
echo.

REM --- Activate the virtual environment ---
call venv\Scripts\activate.bat

REM --- Upgrade pip ---
echo [3/4] Upgrading pip and installing dependencies...
python -m pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo ERROR: Failed to install dependencies.
    echo Check your internet connection and try again.
    pause
    exit /b 1
)
echo       Dependencies installed successfully.
echo.

REM --- Install Playwright browsers ---
echo [4/4] The Autopilot initializes its local database on first launch.
echo.

echo ============================================================
echo.
echo    Setup complete! Run start.bat to launch
echo    the local dashboard at http://127.0.0.1:8000
echo.
echo    Before your first run, make sure to configure:
echo    - Import an AliExpress affiliate feed in the Feed tab
echo    - Configure optional channel credentials in the dashboard
echo.
echo    See README.md for detailed instructions.
echo.
echo ============================================================
echo.
pause
