@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
if errorlevel 1 goto fail
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
if errorlevel 1 goto fail

echo Open http://127.0.0.1:8711 after startup.
python -m uvicorn app:app --host 127.0.0.1 --port 8711
:fail
pause
