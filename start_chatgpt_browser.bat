@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Start a dedicated Microsoft Edge profile with a local debugging port for
rem ChatGPT web. This profile is isolated from the everyday browser.
rem start.bat also auto-starts this browser by default. It opens DeepSeek web
rem in a separate debug window; log in to DeepSeek there once.
rem This script remains useful for manually pre-warming the ChatGPT window.
set "BROWSER="
if not defined BROWSER if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER if exist "%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"

if not defined BROWSER (
    echo [AutoAnswer] Microsoft Edge was not found.
    echo Install Microsoft Edge, then rerun this script.
    pause
    exit /b 1
)

set "PROFILE=%LOCALAPPDATA%\AutoAnswer_ai\chatgpt-browser-profile"
if not exist "%PROFILE%" mkdir "%PROFILE%"

echo [AutoAnswer] Starting the dedicated Microsoft Edge for ChatGPT...
echo   Browser: %BROWSER%
echo   Profile: %PROFILE%
echo.
echo   1. Log in to ChatGPT at https://chatgpt.com/ in the window that opens.
echo   2. Complete any Cloudflare/verification prompts manually.
echo   3. Keep that Edge window open (you can put it behind other windows).
echo   4. Start the app with start.bat; it opens DeepSeek in a separate debug window.
echo   5. Log in to DeepSeek once in that separate window.
echo   6. Close the Edge windows when you no longer need the web modes.
echo.

start "" "%BROWSER%" --remote-debugging-port=9222 --remote-debugging-address=127.0.0.1 --user-data-dir="%PROFILE%" --no-first-run --no-default-browser-check --disable-session-crashed-bubble --disable-features=SessionRestore --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows --new-window "https://chatgpt.com/"
exit /b 0
