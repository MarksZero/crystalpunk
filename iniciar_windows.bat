@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 (echo No se pudo crear el entorno. Instala Python 3.11 o 3.12.& pause & exit /b 1)
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (echo Fallo la instalacion de dependencias.& pause & exit /b 1)
echo Abre http://127.0.0.1:8550 en el navegador si no se abre solo.
".venv\Scripts\python.exe" iniciar.py
pause
