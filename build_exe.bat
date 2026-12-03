@echo off
title Build HL Bot Online EXE
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --icon "hl_bot_online\assets\app_icon.ico" --add-data "hl_bot_online\assets;hl_bot_online\assets" --name "HL Bot Online" main.py
echo.
echo Build finished! Check dist\HL Bot Online.exe
pause
