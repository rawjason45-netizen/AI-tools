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
echo Python dependencies installed.
for %%I in (agy.exe) do if not "%%~$PATH:I"=="" goto agy_found
if exist "%LOCALAPPDATA%\agy\bin\agy.exe" goto agy_local
echo.
echo Antigravity CLI ^(agy.exe^) was not found. The desktop app alone cannot refresh this monitor's token.
echo Install the official CLI in PowerShell:
echo   irm https://antigravity.google/cli/install.ps1 ^| iex
echo Then run agy models; if not signed in, run agy and complete Google sign-in.
goto finished
:agy_local
echo Antigravity CLI found at %%LOCALAPPDATA%%\agy\bin\agy.exe.
echo In PowerShell run: ^& "$env:LOCALAPPDATA\agy\bin\agy.exe" models
echo If not signed in, run the same executable without models to sign in.
goto finished
:agy_found
echo Antigravity CLI found on PATH. Run agy models to verify it.
echo If not signed in, run agy and complete Google sign-in.
:finished
echo Launch the monitor using the VBS launcher.
pause
exit /b 0
:fail
echo Installation failed. See the error above.
pause
exit /b 1
