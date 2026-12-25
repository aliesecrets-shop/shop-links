@echo off
cd /d C:\Users\maike\.gemini\antigravity\scratch\aliexpress-automation
echo Activating virtual environment...
call venv\Scripts\activate.bat
echo Launching YouTube Uploader Test...
python youtube_uploader.py
echo.
echo Upload script finished.
pause
