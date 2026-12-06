@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" run.py followups >> logs\followups.log 2>&1
