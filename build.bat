@echo off
REM unlocker.exe duzeltmek ucun bu fayla iki defe klik et.
python -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --windowed --hidden-import pystray._win32 --collect-all sounddevice --name HuaweiModem run_panel.py
echo.
echo Hazir! Exe: dist\HuaweiModem.exe
pause
