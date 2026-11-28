@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller || (pause & exit /b 1)
python -m PyInstaller --noconfirm --onefile --windowed --name TaskDeck taskdeck.py || (pause & exit /b 1)
echo Your program is here: dist\TaskDeck.exe
pause
