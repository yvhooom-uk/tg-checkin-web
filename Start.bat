@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto fail
)
".venv\Scripts\python.exe" -c "import aiohttp,telethon,qrcode,PIL,tzdata,tomllib" 2>nul || ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
".venv\Scripts\python.exe" checkin.py web
exit /b
:fail
echo Check Python 3.11+ and network connectivity.
pause
