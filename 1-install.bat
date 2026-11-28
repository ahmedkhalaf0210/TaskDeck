@echo off
cd /d "%~dp0"
python --version >nul 2>&1 || (echo Python is not installed. Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH". & pause & exit /b 1)
python -m pip install -r requirements.txt || (echo Installation failed. & pause & exit /b 1)
echo Done. Now run 2-run.bat
pause
