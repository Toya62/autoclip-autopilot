@echo off
setlocal enabledelayedexpansion

set "AUTOPILOT_DIR=%~dp0"
if "%AUTOPILOT_DIR:~-1%"=="\" set "AUTOPILOT_DIR=%AUTOPILOT_DIR:~0,-1%"
for %%I in ("%AUTOPILOT_DIR%\..") do set "ROOT_DIR=%%~fI"
set "AUTOCLIP_DIR=%ROOT_DIR%\autoclip"
set "MPT_DIR=%ROOT_DIR%\MoneyPrinterTurbo"

echo ==^> Setting up AutoClip + MoneyPrinterTurbo in %ROOT_DIR%

where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo Installing FFmpeg via winget...
  winget install --id Gyan.FFmpeg -e --accept-package-agreements --accept-source-agreements
)

where uv >nul 2>&1
if errorlevel 1 (
  echo Installing uv via winget...
  winget install --id astral-sh.uv -e --accept-package-agreements --accept-source-agreements
  set "PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
)

if not exist "%AUTOCLIP_DIR%" (
  git clone https://github.com/zhouxiaoka/autoclip.git "%AUTOCLIP_DIR%"
)

if not exist "%MPT_DIR%" (
  git clone https://github.com/Toya62/MoneyPrinterTurbo.git "%MPT_DIR%"
)

if not exist "%AUTOCLIP_DIR%\.venv" (
  uv venv --python 3.11 "%AUTOCLIP_DIR%\.venv"
)
uv pip install --python "%AUTOCLIP_DIR%\.venv\Scripts\python.exe" -r "%AUTOPILOT_DIR%\requirements.txt"
if exist "%AUTOCLIP_DIR%\requirements.txt" (
  uv pip install --python "%AUTOCLIP_DIR%\.venv\Scripts\python.exe" -r "%AUTOCLIP_DIR%\requirements.txt"
)

if not exist "%MPT_DIR%\.venv" (
  uv venv --python 3.11 "%MPT_DIR%\.venv"
)
uv pip install --python "%MPT_DIR%\.venv\Scripts\python.exe" -r "%MPT_DIR%\requirements.txt"

if not exist "%MPT_DIR%\config.toml" if exist "%MPT_DIR%\config.example.toml" (
  copy "%MPT_DIR%\config.example.toml" "%MPT_DIR%\config.toml" >nul
  "%MPT_DIR%\.venv\Scripts\python.exe" -c "from pathlib import Path; p=Path(r'%MPT_DIR%\config.toml'); t=p.read_text(encoding='utf-8').replace('subtitle_provider = \"edge\"','subtitle_provider = \"whisper\"').replace('model_size = \"large-v3\"','model_size = \"small\"'); p.write_text(t,encoding='utf-8')"
)

echo.
echo Setup complete! Double-click start.bat (or run start.bat) to launch.
pause
