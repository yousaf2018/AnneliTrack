@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AnneliTrack Installer

echo ============================================================
echo  AnneliTrack Installer for Windows
echo ============================================================
echo.
echo This will:
echo   1. Find Python 3.10 or newer on your machine
echo   2. Create a virtual environment in .venv
echo   3. Install AnneliTrack and all its dependencies into it
echo   4. Verify the installation
echo.
echo Safe to re-run: a healthy .venv is reused, a broken one is rebuilt.
echo.

REM ------------------------------------------------------------- Find Python
set "PY_CMD="
for %%V in (3.13 3.12 3.11 3.10) do (
  if not defined PY_CMD (
    py -%%V -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -%%V"
  )
)
if not defined PY_CMD (
  py -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PY_CMD=py"
)
if not defined PY_CMD (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PY_CMD=python"
)
if not defined PY_CMD goto :no_python

echo Found Python via: %PY_CMD%
%PY_CMD% --version
echo.

REM ------------------------------------------------------------- Virtual env
set "VENV_PY=.venv\Scripts\python.exe"
set "NEED_CREATE="
if exist "%VENV_PY%" (
  "%VENV_PY%" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
  if errorlevel 1 set "NEED_CREATE=1"
) else (
  set "NEED_CREATE=1"
)

if defined NEED_CREATE (
  if exist ".venv\" (
    echo Existing .venv is missing or unusable - recreating it...
    rmdir /s /q ".venv"
  )
  echo Creating virtual environment in .venv ...
  %PY_CMD% -m venv .venv
  if errorlevel 1 goto :venv_failed
  echo Virtual environment created.
) else (
  echo Reusing existing virtual environment: .venv
)
echo.

REM ------------------------------------------------------------- Packages
echo Upgrading pip ...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 goto :pip_failed

echo.
echo Installing AnneliTrack dependencies - this can take a few minutes...
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 goto :pip_failed
"%VENV_PY%" -m pip install -e ".[gui]"
if errorlevel 1 goto :pip_failed
echo Dependencies installed.
echo.

REM ------------------------------------------------------------- Verify
echo Verifying installation ...
"%VENV_PY%" -c "import annelitrack, cv2, matplotlib, numpy, openpyxl, pandas, yaml"
if errorlevel 1 goto :verify_failed
"%VENV_PY%" -m annelitrack --help >nul 2>&1
if errorlevel 1 goto :verify_failed
echo OK: AnneliTrack imports and the CLI runs.

"%VENV_PY%" -c "import tkinter" >nul 2>&1
if errorlevel 1 (
  echo WARNING: Tkinter was not found in this Python, so the GUI window cannot open.
  echo The command-line interface still works. The standard python.org installer
  echo for Windows includes Tkinter - re-running it and choosing "Modify" fixes this.
)
echo.
echo ============================================================
echo  Installation complete!
echo ============================================================
echo.
echo   Launch the GUI:  double-click  run.bat
echo   Or from a terminal:
echo       run.bat
echo       run.bat cli run --config config\experiment.yaml
echo.
goto :done_ok

REM ------------------------------------------------------------- Failures
:no_python
echo [ERROR] No Python 3.10 or newer was found on this machine.
echo.
echo Please install Python 3.11 or newer from https://www.python.org/downloads/
echo During installation, tick:  "Add python.exe to PATH"
echo If the Microsoft Store opens instead, close it and use the python.org installer.
echo Then double-click install.bat again.
set "EXITCODE=1"
goto :finish_fail

:venv_failed
echo [ERROR] Creating the virtual environment failed.
echo Try again, and make sure no antivirus is blocking the .venv folder.
echo If in doubt, delete the .venv folder and run install.bat again.
set "EXITCODE=1"
goto :finish_fail

:pip_failed
echo [ERROR] Installing packages with pip failed.
echo Check your internet connection and read the pip output above for details.
set "EXITCODE=1"
goto :finish_fail

:verify_failed
echo [ERROR] Verification failed: a required package could not be imported.
echo Re-run install.bat, or check the error output above.
set "EXITCODE=1"
goto :finish_fail

:done_ok
set "EXITCODE=0"
goto :finish

:finish_fail
echo.

:finish
echo Press any key to close this window...
pause >nul
exit /b %EXITCODE%
