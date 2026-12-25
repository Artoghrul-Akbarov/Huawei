@echo off
REM unlocker.exe duzeltmek ucun bu fayla iki defe klik et.
python -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt pyinstaller
python -m modemkit.appicon assets\app.ico
pyinstaller --onefile --windowed --icon assets\app.ico --hidden-import pystray._win32 --collect-all sounddevice --add-data "flasher/driver_setup.exe;." --name HuaweiModem run_panel.py
echo.
echo Hazir! Exe: dist\HuaweiModem.exe
pause
