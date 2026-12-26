@echo off
chcp 65001 >nul
cd /d "%~dp0"
title LED Control - ESP32
set "PY="
py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY goto keinpython
if not exist "werkzeug\Scripts\python.exe" %PY% -m venv werkzeug
if not exist "werkzeug\Scripts\python.exe" goto fehler
echo Bereite Werkzeuge vor ...
"werkzeug\Scripts\python.exe" -m pip install -q --disable-pip-version-check esptool==5.7.0 mpremote==1.29.0
if errorlevel 1 goto fehler
"werkzeug\Scripts\python.exe" start.py
goto ende
:keinpython
echo Python fehlt auf diesem PC. Dieser Befehl installiert es:
echo.
echo    winget install Python.Python.3.13
echo.
echo Danach START.bat noch einmal starten.
goto ende
:fehler
echo Die Werkzeuge konnten nicht eingerichtet werden.
:ende
echo.
pause
