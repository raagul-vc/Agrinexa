@echo off
rem AgriNexa - start the platform on this computer (http://127.0.0.1:8600)
rem Data, database and Python environment live in C:\AgriNexaData (outside OneDrive).
title AgriNexa server
cd /d "%~dp0"
if "%AGRINEXA_DATA_DIR%"=="" set AGRINEXA_DATA_DIR=C:\AgriNexaData
set PY=C:\AgriNexaData\venv\Scripts\python.exe
if not exist "%PY%" (
  echo Python environment not found at %PY%
  echo See docs\USER_GUIDE.md, section "Installing on a new computer".
  pause
  exit /b 1
)
if not exist "app\web\dist\index.html" (
  echo The web app is not built yet. Run:  cd app\web ^&^& npm install ^&^& npm run build
  pause
  exit /b 1
)
echo Starting AgriNexa ... keep this window open while you use the app. Close it to stop.
start "" /b cmd /c "timeout /t 6 >nul & start http://127.0.0.1:8600"
"%PY%" -I -m uvicorn --app-dir app\backend agrinexa.main:app --host 127.0.0.1 --port 8600
pause
