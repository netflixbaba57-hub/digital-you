@echo off
REM Digital You — install the backend on your Windows PC (Phase 11).
REM Mobile app only: this installs the FastAPI backend your phone talks
REM to over the LAN. There is no Windows desktop app / exe in this project.
REM Run once from the repo root, or double-click this file.
REM Requires: Python 3.11+ on PATH (tick "Add python.exe to PATH" at install).
setlocal
cd /d "%~dp0..\backend"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found on PATH. Install Python 3.11+ from
  echo https://www.python.org/downloads/windows/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)

if not exist .env (
  echo Copying .env.example to .env — edit it for Ollama / integrations later.
  copy /y .env.example .env >nul
) else (
  echo .env already exists — leaving it alone.
)

if not exist .venv (
  echo Creating virtual environment .venv ...
  python -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Could not create the virtual environment.
    pause
    exit /b 1
  )
)

echo Installing backend dependencies ...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] pip install failed. Check your internet connection and try again.
  pause
  exit /b 1
)

echo.
echo Backend installed. Start it with scripts\start-backend.bat
echo Then check http://localhost:8000/health in a browser.
echo Optional voice tools (Whisper + Piper): pip install -r requirements-voice.txt
pause
