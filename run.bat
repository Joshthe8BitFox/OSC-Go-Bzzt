@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\.pishock-ready" (
  call setup_venv.bat
  if errorlevel 1 exit /b 1
)

set "PYTHONPATH=%CD%\src"
".venv\Scripts\python.exe" -m pishock_studio.app
if errorlevel 1 goto :failed
exit /b 0

:failed
echo.
echo OSC-Go-Bzzt stopped because of the error shown above.
pause
exit /b 1
