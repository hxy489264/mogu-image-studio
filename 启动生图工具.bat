@echo off
cd /d "%~dp0"
set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe"
set "PYW=C:\Users\Administrator\AppData\Local\Programs\Python\Python313\pythonw.exe"
if not exist "%PY%" set "PY=python.exe"
if not exist "%PYW%" set "PYW=%PY%"
rem selftest mode needs console output, keep window
if "%~1"=="--selftest" (
    "%PY%" "doubao_gui.py" %*
    if errorlevel 1 pause
    exit /b 0
)
rem normal launch: pythonw has no console, start+return closes this window
start "" "%PYW%" "doubao_gui.py" %*
