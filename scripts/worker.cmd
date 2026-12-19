@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" call scripts\setup.cmd
if errorlevel 1 exit /b 1
if "%~1"=="" (
  echo Usage: scripts\worker.cmd https://YOUR-MINI.YOUR-TAILNET.ts.net
  exit /b 1
)
".venv\Scripts\python.exe" -m molrelay worker --url "%~1"
exit /b %errorlevel%
