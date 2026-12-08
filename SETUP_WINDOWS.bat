@echo off
setlocal
cd /d "%~dp0"
echo Installing free local dependencies for PlayThru Studio, including AI and subtitle Python packages.
if /I "%~1"=="--yes" set "PLAYTHRU_SETUP_UNATTENDED=1"
if not defined PLAYTHRU_SETUP_UNATTENDED (
  choice /M "Install dependencies now"
  if errorlevel 2 exit /b 0
)
if exist ".venv\Scripts\python.exe" goto dependencies
py -3.12 -V >nul 2>nul
if errorlevel 1 winget install --id Python.Python.3.12 -e --source winget
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
  "%LocalAppData%\Programs\Python\Python312\python.exe" -m venv .venv
) else (
  py -3.12 -m venv .venv
)
if errorlevel 1 goto failed
:dependencies
".venv\Scripts\python.exe" -c "import studio; studio.tool('ffmpeg'); studio.tool('ffprobe')" >nul 2>nul
if errorlevel 1 (
  winget install --id Gyan.FFmpeg -e --source winget
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements-ai.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto failed
".venv\Scripts\python.exe" studio.py --check-dependencies
if errorlevel 1 goto failed
echo Close this window and double-click START_PLAYTHRU.bat.
echo If Ollama is missing, run SETUP_AI_WINDOWS.bat to install the optional runtime.
if not defined PLAYTHRU_SETUP_UNATTENDED pause
exit /b 0
:failed
echo Setup failed. Check the messages above and rerun this helper.
if not defined PLAYTHRU_SETUP_UNATTENDED pause
exit /b 1
