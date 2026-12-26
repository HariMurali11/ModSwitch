@echo off
cd /d "%~dp0"
py -3 -m pip install pyinstaller==6.16.0 || goto :fail
py -3 -m PyInstaller --onefile --windowed --name ModSwitch mod_manager.py || goto :fail
echo Done: dist\ModSwitch.exe
pause
exit /b
:fail
echo Build failed.
pause
exit /b 1
