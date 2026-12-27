@echo off
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"

set "PY=%CD%\.venv\Scripts\python.exe"
if exist "%PY%" goto run
set "PY=%CD%\..\.venv\Scripts\python.exe"
if exist "%PY%" goto run

echo [AutoAnswer] Python environment not found.
echo Run setup.bat first, or create a virtual environment and install requirements.txt.
echo   python -m venv .venv
echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
pause
exit /b 1

:run
"%PY%" -u main.py
echo.
pause
exit /b 0
