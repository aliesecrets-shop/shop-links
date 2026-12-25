@echo off
title AliExpress Affiliate Automation - Setup
echo.
echo ============================================================
echo    AliExpress Affiliate Automation - First-Time Setup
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
echo [3/5] Upgrading pip and installing dependencies...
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
echo [4/5] Installing Playwright Chromium browser...
playwright install chromium --with-deps
if errorlevel 1 (
    echo WARNING: Playwright browser install may have had issues.
    echo You can try running this manually: playwright install chromium
)
echo.

REM --- Create data directories ---
echo [5/5] Creating project directories and initializing database...
if not exist "data" mkdir data
if not exist "temp_images" mkdir temp_images
if not exist "static" mkdir static

REM --- Initialize the SQLite DB ---
python -c "from db_manager import init_db; init_db(); print('       Database initialized successfully.')"
echo.

echo ============================================================
echo.
echo    Setup complete! You can now run start.bat to launch
echo    the dashboard at http://localhost:8000
echo.
echo    Before your first run, make sure to configure:
echo    - Telegram Bot Token (from @BotFather)
echo    - Telegram Channel ID
echo    - AliExpress Affiliate Tag
echo.
echo    See README.md for detailed instructions.
echo.
echo ============================================================
echo.
pause
