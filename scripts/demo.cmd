@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" call scripts\setup.cmd
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m molrelay demo
if errorlevel 1 goto fail
if not defined CI pause
exit /b 0
:fail
echo Check Python 3.12 x64 and the setup output.
if not defined CI pause
exit /b 1
