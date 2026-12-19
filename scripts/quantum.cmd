@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" call scripts\setup.cmd
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m molrelay quantum %*
exit /b %errorlevel%
