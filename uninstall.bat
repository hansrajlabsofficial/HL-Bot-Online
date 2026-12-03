@echo off
title Uninstall HL Bot Online
cd /d "%~dp0"
echo ============================================
echo   HL Bot Online - Complete Uninstaller
echo ============================================
echo.
python "%~dp0main.py" --uninstall --remove-app-files
pause
