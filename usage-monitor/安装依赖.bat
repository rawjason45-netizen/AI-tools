@echo off
cd /d "%~dp0"
set "PYTHON_CMD="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PYTHON_CMD=py -3"
if defined PYTHON_CMD goto have_python
python --version >nul 2>&1
if not errorlevel 1 set "PYTHON_CMD=python"
if defined PYTHON_CMD goto have_python
echo Python not found. Install Python 3.10 or newer and enable the launcher or PATH.
pause
exit /b 1
:have_python
%PYTHON_CMD% -m venv .venv
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo Installation complete. Run the VBS launcher.
pause
exit /b 0
:fail
echo Installation failed. See the error above.
pause
exit /b 1
