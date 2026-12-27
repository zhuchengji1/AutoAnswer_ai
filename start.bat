@echo off
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"

set "VENV=%CD%\.venv"
if not exist "%VENV%\pyvenv.cfg" set "VENV=%CD%\..\.venv"
if not exist "%VENV%\pyvenv.cfg" goto notfound

rem Use the base interpreter recorded in pyvenv.cfg, with the venv's
rem site-packages on PYTHONPATH. Some sandboxed work folders mark the
rem .venv\Scripts\python.exe launcher as Low integrity; launching that
rem launcher would prevent global keyboard hooks from seeing input in
rem a normal-integrity browser. The base interpreter runs at the
rem integrity level of the launching shell (normal Explorer = Medium).
set "BASEPY="
set "BASEHOME="
for /f "usebackq tokens=1,* delims== " %%a in ("%VENV%\pyvenv.cfg") do (
    if /i "%%a"=="executable" set "BASEPY=%%b"
    if /i "%%a"=="home" set "BASEHOME=%%b"
)
if not defined BASEPY if defined BASEHOME if exist "%BASEHOME%\python.exe" set "BASEPY=%BASEHOME%\python.exe"
if defined BASEPY if not exist "%BASEPY%" set "BASEPY="

if defined BASEPY goto run

set "BASEPY=%VENV%\Scripts\python.exe"
if not exist "%BASEPY%" goto notfound

:run
set "PYTHONPATH=%VENV%\Lib\site-packages"
"%BASEPY%" -u main.py
echo.
pause
exit /b 0

:notfound
echo [AutoAnswer] Python environment not found.
echo Run setup.bat first, or create a virtual environment and install requirements.txt.
echo   python -m venv .venv
echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
pause
exit /b 1
