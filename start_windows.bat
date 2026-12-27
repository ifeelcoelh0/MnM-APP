@echo off
cd /d "%~dp0"
py -3.12 app.py
if errorlevel 1 (
  echo.
  echo Confirma que o Python 3.12 esta instalado e que executaste install_windows.bat.
  pause
)
