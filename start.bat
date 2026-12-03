@echo off
setlocal

set "AUTOPILOT_DIR=%~dp0"
if "%AUTOPILOT_DIR:~-1%"=="\" set "AUTOPILOT_DIR=%AUTOPILOT_DIR:~0,-1%"
for %%I in ("%AUTOPILOT_DIR%\..") do set "ROOT_DIR=%%~fI"
set "MPT_DIR=%ROOT_DIR%\MoneyPrinterTurbo"

if not exist "%MPT_DIR%\.venv\Scripts\streamlit.exe" (
  echo Run setup.bat first!
  pause
  exit /b 1
)

echo Starting MoneyPrinterTurbo WebUI on http://localhost:8501 ...
start "MoneyPrinterTurbo" cmd /k "cd /d ""%MPT_DIR%"" && ""%MPT_DIR%\.venv\Scripts\streamlit.exe"" run webui\Main.py --server.port 8501 --server.headless true"

echo Starting AutoClip Control Center on http://localhost:8502 ...
start "AutoClip Control Center" cmd /k "cd /d ""%AUTOPILOT_DIR%"" && ""%MPT_DIR%\.venv\Scripts\streamlit.exe"" run dashboard.py --server.port 8502 --server.headless true"

timeout /t 4 /nobreak >nul
start "" "http://localhost:8502"
start "" "http://localhost:8501"
