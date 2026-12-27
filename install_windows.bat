@echo off
cd /d "%~dp0"
py -3.12 -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Error: check Python 3.12 with: py -3.12 --version
  pause
  exit /b 1
)
echo Dependencies installed for Python 3.12.
pause
