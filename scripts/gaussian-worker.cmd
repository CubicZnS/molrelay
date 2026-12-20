@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" call scripts\setup.cmd
if errorlevel 1 exit /b 1
if "%~1"=="" (
  echo Usage: scripts\gaussian-worker.cmd https://YOUR-MINI.YOUR-TAILNET.ts.net [--name win01]
  exit /b 1
)
".venv\Scripts\python.exe" -m molrelay worker --engine gaussian-v1 --url "%~1" %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%
