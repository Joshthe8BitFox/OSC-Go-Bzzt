@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_CMD="
where python >nul 2>nul && set "PYTHON_CMD=python"
if not defined PYTHON_CMD where python3 >nul 2>nul && set "PYTHON_CMD=python3"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Python\bin\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Python\bin\python.exe"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PYTHON_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python314\python.exe" set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python314\python.exe"

if not defined PYTHON_CMD (
  echo ERROR: Python 3.11 or newer was not found.
  echo Install the 64-bit Python from python.org with Tcl/Tk and PATH enabled.
  goto :failed
)

echo Validating Python and its desktop GUI runtime...
"%PYTHON_CMD%" -c "import sys; sys.version_info[:2] < (3,11) and sys.exit(2); import tkinter; r=tkinter.Tk(); r.withdraw(); r.destroy()"
if errorlevel 1 (
  echo.
  echo ERROR: This Python installation does not include a working Tcl/Tk runtime.
  echo Re-run the official Python installer, choose Modify, and enable "tcl/tk and IDLE".
  goto :failed
)

if exist ".venv" (
  echo Removing an incomplete previous environment...
  rmdir /s /q ".venv"
)

echo Creating controlled environment at %CD%\.venv ...
"%PYTHON_CMD%" -m venv ".venv"
if errorlevel 1 goto :failed

echo Installing serial Hub and driver-free OSCQuery support...
".venv\Scripts\python.exe" -m pip install "pyserial>=3.5" "zeroconf>=0.150"
if errorlevel 1 goto :failed

set "PYTHONPATH=%CD%\src"
".venv\Scripts\python.exe" -c "import tkinter, serial, zeroconf, pishock_studio.app; print('OSC-Go-Bzzt environment ready.')"
if errorlevel 1 goto :failed
type nul > ".venv\.pishock-ready"
exit /b 0

:failed
echo.
echo Virtual environment setup failed. The error is shown above.
pause
exit /b 1
