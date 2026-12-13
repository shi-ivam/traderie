@echo off
title Traderie Royale High Dashboard - keep this window open
cd /d %~dp0
echo === Traderie Royale High dashboard ===

rem --- Find a Python 3.12+ (try the py launcher versions, then python) ---
set "PY="
py -3.12 -c "import sys; sys.exit(0 if sys.version_info>=(3,12) else 1)" 2>nul && set "PY=py -3.12" && goto :pyfound
py -3.13 -c "import sys; sys.exit(0 if sys.version_info>=(3,12) else 1)" 2>nul && set "PY=py -3.13" && goto :pyfound
py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,12) else 1)" 2>nul && set "PY=py -3" && goto :pyfound
python -c "import sys; sys.exit(0 if sys.version_info>=(3,12) else 1)" 2>nul && set "PY=python" && goto :pyfound
echo.
echo ERROR: Python 3.12 or newer was not found.
echo Please install it from https://www.python.org/downloads/
echo IMPORTANT: tick "Add python.exe to PATH" during installation.
echo Then double-click start.bat again.
pause
exit /b 1

:pyfound
echo Using Python: %PY%

rem --- Virtual environment + dependencies (first run only, ~1 minute) ---
if not exist ".venv\Scripts\python.exe" (
  echo First run: creating environment...
  %PY% -m venv .venv
)
if not exist ".venv\Scripts\pip.exe" .venv\Scripts\python -m ensurepip --upgrade >nul 2>&1
.venv\Scripts\python -m pip install --quiet --upgrade pip
.venv\Scripts\python -m pip install --quiet -e .

rem --- Browser: prefer installed Google Chrome, else bundled Chromium ---
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" goto :chromeok
if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" goto :chromeok
if exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" goto :chromeok
echo Google Chrome not found - installing bundled Chromium browser ^(first run only^)...
.venv\Scripts\python -m playwright install chromium
set PLAYWRIGHT_BROWSER=chromium
echo Using bundled Chromium. ^(Installing Google Chrome later also works.^)
goto :chromedone
:chromeok
echo Using installed Google Chrome.
:chromedone

rem --- Settings file (created once) ---
if not exist .env copy .env.example .env >nul

rem --- Already running? ---
.venv\Scripts\python -c "import socket; s=socket.socket(); s.settimeout(0.5); raise SystemExit(0 if s.connect_ex(('127.0.0.1', 8795)) == 0 else 1)" && goto :already
goto :startrun

:already
echo Dashboard is already running - opening http://127.0.0.1:8795/
start "" http://127.0.0.1:8795
pause
exit /b 0

:startrun
echo.
echo Starting dashboard - your browser will open at http://127.0.0.1:8795/ in a few seconds.
echo KEEP THIS WINDOW OPEN while you use Traderie. Close it to stop.
echo.
start "" /b cmd /c "ping 127.0.0.1 -n 4 >nul && start http://127.0.0.1:8795"
.venv\Scripts\python scripts\dashboard.py --port 8795
echo.
echo Traderie stopped. You can close this window now.
pause >nul
