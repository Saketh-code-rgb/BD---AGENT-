@echo off
cd /d "%~dp0"
echo Starting Human Archive BD Agent at http://127.0.0.1:8000 ...
echo Keep this window open while you use the app.
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe server.py
pause
