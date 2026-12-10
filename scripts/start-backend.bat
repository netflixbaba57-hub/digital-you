@echo off
REM Digital You — start the backend (Phase 11).
REM Serves the Flutter phone app over your LAN on http://0.0.0.0:8000.
REM Keep this window open while you use the app; close it (Ctrl+C) to stop.
REM If the backend is not installed yet, run scripts\install-backend.bat first.
setlocal
cd /d "%~dp0..\backend"

if not exist .venv\Scripts\activate.bat (
  echo [ERROR] Backend not installed yet. Run scripts\install-backend.bat first.
  pause
  exit /b 1
)

call .venv\Scripts\activate.bat
echo Starting Digital You backend on http://0.0.0.0:8000 ...
echo Health check: http://localhost:8000/health
echo Stop with Ctrl+C in this window, or run scripts\stop-backend.bat
python -m uvicorn main:app --host 0.0.0.0 --port 8000
echo.
echo Backend stopped.
pause
