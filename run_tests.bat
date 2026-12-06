@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
echo Running the end-to-end backend test (under a minute; add --send to email 1 test to yourself)...
.venv\Scripts\python.exe test_end_to_end.py %1 %2
echo.
echo Report saved in reports\e2e_test_report.md
pause
