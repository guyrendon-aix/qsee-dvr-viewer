@echo off
setlocal
set "ROOT=%~dp0"
set "PY=%ROOT%venv\Scripts\python.exe"

if not exist "%PY%" (
    echo Cannot find the virtual environment at:
    echo   %PY%
    echo Create it with: python -m venv venv  ^&^&  venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

rem If the dashboard is already listening, do not start a second watchdog.
netstat -ano | findstr /R /C:"TCP.*:8000.*LISTENING" >nul
if %errorlevel%==0 (
    echo Q-See dashboard is already running on port 8000.
    start "" http://127.0.0.1:8000/
    exit /b 0
)

cd /d "%ROOT%"
start "QSee DVR Watchdog" /min "%PY%" run_guard.py
echo Q-See DVR watchdog started in a minimized window.
echo Logs: %ROOT%run_guard.log
timeout /t 2 >nul
start "" http://127.0.0.1:8000/
exit /b 0
