@echo off
cd /d "%~dp0"
py -3.12 app.py
if errorlevel 1 (
  echo.
  echo Check that Python 3.12 is installed and that you ran install_windows.bat.
  pause
)
