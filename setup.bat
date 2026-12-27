@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "VENV=%CD%\.venv"
set "PY=%VENV%\Scripts\python.exe"

if exist "%PY%" goto install

where python >nul 2>nul
if errorlevel 1 (
    echo [AutoAnswer] Python 3.10+ was not found on PATH.
    echo Install Python 3.10 or newer, enable "Add Python to PATH", then rerun setup.bat.
    exit /b 1
)

echo [AutoAnswer] Creating virtual environment in .venv ...
python -m venv "%VENV%"
if errorlevel 1 (
    echo [AutoAnswer] Failed to create the virtual environment.
    exit /b 1
)

:install
echo [AutoAnswer] Installing dependencies ...
"%PY%" -m pip install --upgrade pip
if errorlevel 1 exit /b 1
"%PY%" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1

if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    echo [AutoAnswer] Created .env from .env.example.
) else (
    echo [AutoAnswer] Existing .env kept unchanged.
)

echo.
echo [AutoAnswer] Installation complete.
echo.
echo Next steps:
echo   1. Start with start.bat. By default only the ChatGPT debug window is opened.
echo   2. Log in to ChatGPT once and keep the window open.
echo   3. DeepSeek backup is off by default. start.bat asks once per run; default is No.
echo   4. Optional check: .venv\Scripts\python.exe verify_install.py
echo   5. Open a question page, bind it with Ctrl+Alt+B, then press Ctrl+F2.
echo.
exit /b 0
