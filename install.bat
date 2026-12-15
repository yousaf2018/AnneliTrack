@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title AnneliTrack Installer

set "VENV_DIR=.venv"
set "PY_PIP_ARGS=--trusted-host pypi.org --trusted-host files.pythonhosted.org"

echo ============================================================
echo  AnneliTrack Installer for Windows
echo ============================================================
echo.
echo This one script will:
echo   1. Check your system clock (wrong date breaks SSL downloads)
echo   2. Find Python 3.10+, or install it automatically if missing
echo   3. Create a virtual environment in .venv
echo   4. Install AnneliTrack and all dependencies into it
echo   5. Verify the installation
echo.
echo Safe to re-run: a healthy .venv is reused, a broken one is rebuilt.
echo.

REM ------------------------------------------------------------- 1. System clock check
echo [1/6] Checking system date and time...
date /t
time /t
echo.
echo NOTE: The pip errors below ("certificate ... current system clock")
echo       almost always mean your PC's date/time is wrong. Fix it first:
echo         - Settings -> Time ^& language -> Date ^& time -> "Sync now", or
echo         - Run Command Prompt as Administrator and type:  w32tm /resync
echo       Then re-run install.bat.
echo.

REM ------------------------------------------------------------- 2. Find or install Python
echo [2/6] Looking for Python 3.10 or newer...
call :find_python
if errorlevel 1 (
    echo.
    echo Python 3.10+ was not found. Attempting to install it automatically via winget...
    where winget >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] winget is not available on this machine and Python was not found.
        echo Please install Python 3.11+ manually from https://www.python.org/downloads/
        echo During install tick: "Add python.exe to PATH"
        echo Then double-click install.bat again.
        goto :finish_fail
    )
    winget install Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo [WARNING] winget install did not complete. You may need to restart or
        echo install Python manually from https://www.python.org/downloads/
        echo Then re-run install.bat.
        goto :finish_fail
    )
    echo.
    echo Re-checking for Python after winget install...
    call :find_python
    if errorlevel 1 (
        echo [ERROR] Python still not found after winget install.
        echo Close and re-open this command window (so PATH picks up the new Python),
        echo then re-run install.bat.
        goto :finish_fail
    )
)

echo Found Python via: %PY_CMD%
%PY_CMD% --version
echo.

REM ------------------------------------------------------------- 3. Virtual env
echo [3/6] Setting up virtual environment (.venv)...
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "NEED_CREATE="
if exist "%VENV_PY%" (
    "%VENV_PY%" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if errorlevel 1 set "NEED_CREATE=1"
) else (
    set "NEED_CREATE=1"
)

if defined NEED_CREATE (
    if exist "%VENV_DIR\" (
        echo Existing .venv is missing or unusable - recreating it...
        rmdir /s /q "%VENV_DIR%"
    )
    echo Creating virtual environment in .venv ...
    %PY_CMD% -m venv "%VENV_DIR%"
    if errorlevel 1 goto :venv_failed
    echo Virtual environment created.
) else (
    echo Reusing existing virtual environment: .venv
)
echo.

REM ------------------------------------------------------------- 4. Upgrade pip
echo [4/6] Upgrading pip ...
call :pip_install --upgrade pip
if errorlevel 1 goto :pip_failed
echo.

REM ------------------------------------------------------------- 5. Install dependencies
echo [5/6] Installing AnneliTrack dependencies - this can take a few minutes...
call :pip_install -r requirements.txt
if errorlevel 1 goto :pip_failed
call :pip_install -e ".[gui]"
if errorlevel 1 goto :pip_failed
echo Dependencies installed.
echo.

REM ------------------------------------------------------------- 6. Verify
echo [6/6] Verifying installation ...
"%VENV_PY%" -c "import annelitrack, cv2, matplotlib, numpy, openpyxl, pandas, yaml"
if errorlevel 1 goto :verify_failed
"%VENV_PY%" -m annelitrack --help >nul 2>&1
if errorlevel 1 goto :verify_failed
echo OK: AnneliTrack imports and the CLI runs.

"%VENV_PY%" -c "import tkinter" >nul 2>&1
if errorlevel 1 (
    echo WARNING: Tkinter was not found in this Python, so the GUI window cannot open.
    echo The command-line interface still works. The standard python.org installer
    echo for Windows includes Tkinter - re-run it and choose "Modify" to add Tkinter.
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

REM ============================================================== Subroutines

:find_python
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
if defined PY_CMD exit /b 0
exit /b 1

:pip_install
:: pip install with an automatic --trusted-host retry for SSL/certificate failures.
"%VENV_PY%" -m pip %*
if errorlevel 1 (
    echo.
    echo WARNING: pip failed. Retrying with --trusted-host (works around SSL /
    echo certificate date errors on some Windows machines)...
    "%VENV_PY%" -m pip %PY_PIP_ARGS% %*
    if errorlevel 1 (
        echo.
        echo [ERROR] pip install failed even with --trusted-host.
        echo Check your internet connection, system clock, and antivirus, then re-run install.bat.
        exit /b 1
    )
)
exit /b 0

REM ============================================================== Failures

:no_python
echo [ERROR] No Python 3.10 or newer was found on this machine.
goto :finish_fail

:venv_failed
echo [ERROR] Creating the virtual environment failed.
echo Try again, and make sure no antivirus is blocking the .venv folder.
echo If in doubt, delete the .venv folder and run install.bat again.
goto :finish_fail

:pip_failed
echo [ERROR] Installing packages with pip failed.
echo Common fixes: sync your clock (w32tm /resync as admin), check internet,
echo or temporarily exclude this folder from antivirus, then re-run install.bat.
goto :finish_fail

:verify_failed
echo [ERROR] Verification failed: a required package could not be imported.
echo Re-run install.bat, or check the error output above.
goto :finish_fail

:done_ok
set "EXITCODE=0"
goto :finish

:finish_fail
echo.
set "EXITCODE=1"

:finish
echo Press any key to close this window...
pause >nul
exit /b %EXITCODE%
