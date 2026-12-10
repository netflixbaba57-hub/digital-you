@echo off
REM Digital You — stop the backend (Phase 11).
REM Finds the process listening on port 8000 and stops only that PID.
REM It does NOT kill every Python process on the PC.
setlocal
set "PORT=8000"
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /R /C:":%PORT% .*LISTENING"') do set "PID=%%P"
if "%PID%"=="" (
  echo Nothing is listening on port %PORT% — backend is already stopped.
  pause
  exit /b 0
)
echo Stopping backend (PID %PID% on port %PORT%) ...
taskkill /PID %PID% /F >nul
if errorlevel 1 (
  echo [ERROR] Could not stop PID %PID%. Close the backend window (Ctrl+C) instead.
  pause
  exit /b 1
)
echo Backend stopped.
pause
