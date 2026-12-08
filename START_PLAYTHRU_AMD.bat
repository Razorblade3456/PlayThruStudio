@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run SETUP_AI_WINDOWS.bat first.
  exit /b 1
)
".venv\Scripts\python.exe" ai_server.py %*
pause
