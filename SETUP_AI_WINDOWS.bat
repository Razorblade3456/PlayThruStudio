@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call SETUP_WINDOWS.bat
  if errorlevel 1 goto failed
)
if not exist ".venv\Scripts\python.exe" goto failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements-ai.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto failed
where ollama >nul 2>nul
if not errorlevel 1 goto done
if exist "%LocalAppData%\Programs\Ollama\ollama.exe" goto done
choice /M "Install the local Ollama runtime with winget"
if errorlevel 2 goto done
winget install --id Ollama.Ollama -e --source winget
if errorlevel 1 goto failed
:done
echo Start Ollama, open PlayThru Studio, choose AI Agent, then AI Setup.
echo Model downloads are individually approved in AI Setup.
pause
exit /b 0
:failed
echo Optional AI setup failed. See the error above. General and Reference modes use the base setup.
pause
exit /b 1

