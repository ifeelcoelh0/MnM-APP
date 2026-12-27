@echo off
cd /d "%~dp0"
py -3.12 -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Erro: confirma o Python 3.12 com: py -3.12 --version
  pause
  exit /b 1
)
echo Dependencias instaladas para Python 3.12.
pause
