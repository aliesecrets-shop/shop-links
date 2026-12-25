@echo off
cd /d C:\Users\maike\.gemini\antigravity\scratch\aliexpress-automation
echo Activating virtual environment...
call venv\Scripts\activate.bat
echo Launching YouTube Uploader...
python youtube_uploader.py login
echo.
echo Login script finished.
pause
