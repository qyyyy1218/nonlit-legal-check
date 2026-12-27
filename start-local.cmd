@echo off
setlocal
cd /d "%~dp0"
set "LZT_PYTHON=python"
if exist ".venv\Scripts\python.exe" (
  set "LZT_PYTHON=.venv\Scripts\python.exe"
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python 3.11 or newer is required. No automatic install.
    pause
    exit /b 2
  )
)
"%LZT_PYTHON%" -B -X utf8 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 2)"
if errorlevel 1 (
  echo Python 3.11 or newer is required. No automatic install.
  pause
  exit /b 2
)
if /I "%~1"=="--doctor" goto doctor
"%LZT_PYTHON%" -B -X utf8 -m lztcore doctor --brief
if errorlevel 1 (
  pause
  exit /b 2
)
"%LZT_PYTHON%" -B -X utf8 -m lztcore gui
set "LZT_EXIT=%errorlevel%"
if not "%LZT_EXIT%"=="0" pause
exit /b %LZT_EXIT%
:doctor
"%LZT_PYTHON%" -B -X utf8 -m lztcore doctor
exit /b %errorlevel%
