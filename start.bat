@echo off
setlocal
cd /d "%~dp0"
title Pixoo-Board
set "PATH=%PATH%;%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;%ProgramFiles%\Docker\Docker\resources\bin"
docker info >nul 2>&1 && goto bauen
echo Docker wird gestartet, das dauert einen Moment ...
if exist "%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe" (
  start "" "%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe"
) else (
  start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
)
set /a N=0
:warten
timeout /t 5 /nobreak >nul
docker info >nul 2>&1 && goto bauen
set /a N+=1
if %N% lss 48 goto warten
echo Docker ist nicht gestartet. Oeffne Docker Desktop von Hand und starte diese Datei nochmal.
pause
exit /b 1
:bauen
docker compose up -d --build --wait > start-log.txt 2>&1
if errorlevel 1 (
  type start-log.txt
  pause
  exit /b 1
)
echo Laeuft: http://localhost:8064
for /f "delims=" %%I in ('powershell -NoProfile -Command "(Get-NetIPConfiguration | Where-Object IPv4DefaultGateway | Select-Object -First 1).IPv4Address.IPAddress"') do set "IP=%%I"
echo Handy im WLAN: http://%IP%:8064
>> start-log.txt echo HANDY http://%IP%:8064
start "" http://localhost:8064
timeout /t 15 >nul
