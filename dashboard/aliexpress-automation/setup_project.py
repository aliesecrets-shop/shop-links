import os
import sys
import subprocess
import shutil
from pathlib import Path

# --- Configuration ---
PROJECT_ROOT = Path(__file__).resolve().parent
REQUIRED_DIRS = ["data", "static", "temp_images", "logs"]
VENV_DIR = PROJECT_ROOT / "venv"
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"
SETTINGS_FILE = PROJECT_ROOT / "data" / "settings.json"

def run_command(command, cwd=None, check=True):
    """Run a shell command and print its output."""
    print(f"Executing: {' '.join(command)}")
    try:
        subprocess.run(command, cwd=cwd, check=check, shell=True)
    except subprocess.CalledProcessError as e:
        print(f"Error executing command: {e}")
        if check:
            sys.exit(1)

def setup_venv():
    """Create a virtual environment if it doesn't exist."""
    if not VENV_DIR.exists():
        print("Creating virtual environment...")
        run_command([sys.executable, "-m", "venv", str(VENV_DIR)])
    else:
        print("Virtual environment already exists.")

def get_venv_python():
    """Get the path to the python executable in the venv."""
    if sys.platform == "win32":
        return str(VENV_DIR / "Scripts" / "python.exe")
    return str(VENV_DIR / "bin" / "python")

def install_dependencies():
    """Install dependencies from requirements.txt."""
    python_exe = get_venv_python()
    print("Upgrading pip...")
    run_command([python_exe, "-m", "pip", "install", "--upgrade", "pip"])
    if REQUIREMENTS_FILE.exists():
        print("Installing dependencies from requirements.txt...")
        run_command([python_exe, "-m", "pip", "install", "-r", str(REQUIREMENTS_FILE)])
    else:
        print("requirements.txt not found. Skipping dependency installation.")

def install_playwright():
    """Install Playwright browsers."""
    python_exe = get_venv_python()
    print("Installing Playwright Chromium browser...")
    run_command([python_exe, "-m", "playwright", "install", "chromium", "--with-deps"])

def create_folders():
    """Create necessary project directories."""
    print("Creating project directories...")
    for folder in REQUIRED_DIRS:
        folder_path = PROJECT_ROOT / folder
        if not folder_path.exists():
            folder_path.mkdir(parents=True)
            print(f"Created folder: {folder}")
        else:
            print(f"Folder already exists: {folder}")

def init_settings():
    """Initialize settings.json if it doesn't exist."""
    if not SETTINGS_FILE.exists():
        print("Initializing default settings...")
        # We can call the config.py logic to do this
        python_exe = get_venv_python()
        run_command([python_exe, "-c", "from config import load_settings; load_settings()"])
    else:
        print("settings.json already exists.")

def main():
    print("--- AliExpress Affiliate Automation Setup ---")
    
    # 1. Folders
    create_folders()
    
    # 2. Virtual Env
    setup_venv()
    
    # 3. Dependencies
    install_dependencies()
    
    # 4. Playwright
    install_playwright()
    
    # 5. Settings & DB Initialize
    init_settings()
    
    python_exe = get_venv_python()
    print("Initializing database...")
    run_command([python_exe, "-c", "from db_manager import init_db; init_db()"])
    
    print("\nSetup process completed successfully!")
    print(f"Project root is: {PROJECT_ROOT}")
    print("\nYou can now run the app using 'run_app.bat' or:")
    print(f"{python_exe} app_main.py")

if __name__ == "__main__":
    main()
