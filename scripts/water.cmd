@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
if not exist ".venv\Scripts\python.exe" call scripts\setup.cmd
if errorlevel 1 exit /b 1
set "RUN=%LOCALAPPDATA%\MolRelay\water-%RANDOM%-%RANDOM%"
".venv\Scripts\python.exe" -m molrelay.gaussian prepare "%RUN%"
if errorlevel 1 exit /b 1
echo Prepared input only. Open water.gjf in your local Gaussian installation.
echo Check the completed run with:
echo .venv\Scripts\python.exe -m molrelay.gaussian check "%RUN%"
if not defined CI (
  explorer "%RUN%"
  pause
)
exit /b 0
