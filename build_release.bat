@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo ERROR: Run setup_venv.bat first.
  exit /b 1
)

for /f "delims=" %%P in ('.venv\Scripts\python.exe -c "import sys; print(sys.base_prefix)"') do set "PYTHON_BASE=%%P"

".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.14"
if errorlevel 1 exit /b 1

".venv\Scripts\python.exe" -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name "OSC-Go-Bzzt-v2.0.0" ^
  --paths "src" ^
  --additional-hooks-dir "build_hooks" ^
  --runtime-hook "build_hooks\pyi_rth_tkinter_custom.py" ^
  --hidden-import tkinter ^
  --hidden-import tkinter.ttk ^
  --hidden-import tkinter.messagebox ^
  --hidden-import _tkinter ^
  --add-binary "%PYTHON_BASE%\DLLs\_tkinter.pyd;." ^
  --add-binary "%PYTHON_BASE%\DLLs\tcl86t.dll;." ^
  --add-binary "%PYTHON_BASE%\DLLs\tk86t.dll;." ^
  --add-data "%PYTHON_BASE%\tcl\tcl8.6;_tcl_data" ^
  --add-data "%PYTHON_BASE%\tcl\tk8.6;_tk_data" ^
  --collect-all zeroconf ^
  "osc_go_bzzt.py"
if errorlevel 1 exit /b 1

echo.
echo Release executable: dist\OSC-Go-Bzzt-v2.0.0.exe
