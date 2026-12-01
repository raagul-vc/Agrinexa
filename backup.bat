@echo off
rem AgriNexa - back up database + photos/videos to C:\AgriNexaData\backups (keeps the newest 10)
cd /d "%~dp0"
if "%AGRINEXA_DATA_DIR%"=="" set AGRINEXA_DATA_DIR=C:\AgriNexaData
C:\AgriNexaData\venv\Scripts\python.exe -I tools\backup.py
pause
