@echo off
cd /d "%~dp0"
title PlayThru Studio
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" studio.py %*
) else (
  where py >nul 2>nul
  if errorlevel 1 (python studio.py %*) else (py -3 studio.py %*)
)
if /I "%~1"=="--check-dependencies" exit /b %errorlevel%
if errorlevel 1 echo Unable to start. See README.txt.
pause
