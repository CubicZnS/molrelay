@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || exit /b 1
)
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements-worker.txt || exit /b 1
".venv\Scripts\python.exe" -m molrelay doctor
exit /b %errorlevel%
