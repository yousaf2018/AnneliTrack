@echo off
setlocal EnableExtensions EnableDelayedExpansion

cd /d "%~dp0"
title AnneliTrack Installer

set "VENV_DIR=.venv"
set "PY_PIP_ARGS=--trusted-host pypi.org --trusted-host files.pythonhosted.org"
set "MIN_PY_VER=3.10"
set "RECOMMENDED_PY_VER=3.12"

echo ============================================================
echo  AnneliTrack Installer for Windows
echo ============================================================
echo.
echo This script will:
echo   1. Check system date/time (wrong date breaks SSL/pip downloads)
echo   2. Find Python %MIN_PY_VER%+, or install it automatically if missing
echo   3. Check for Visual Studio Build Tools (needed for some packages)
echo   4. Create a virtual environment in .venv
echo   5. Install AnneliTrack and all dependencies into it
echo   6. Verify the installation
echo.
echo Safe to re-run: a healthy .venv is reused, a broken one is rebuilt.
echo.

REM ------------------------------------------------------------- 1. System clock check
echo [1/7] Checking system date and time...
date /t
time /t
echo.
echo NOTE: If you see pip errors about "certificate verify failed" or
echo       "current system clock", your PC's date/time is likely wrong.
echo       Fix it first:
echo         - Settings ^> Time ^& language ^> Date ^& time ^> "Sync now", or
echo         - Run Command Prompt as Administrator and type:  w32tm /resync
echo       Then re-run install.bat.
echo.

REM ------------------------------------------------------------- 2. Find or install Python
echo [2/7] Looking for Python %MIN_PY_VER% or newer...
call :find_python
if errorlevel 1 (
    echo.
    echo Python %MIN_PY_VER%+ was not found. Attempting to install it automatically...
    call :install_python
    if errorlevel 1 (
        echo.
        echo [ERROR] Automatic Python installation failed.
        echo Please install Python %RECOMMENDED_PY_VER%+ manually from https://www.python.org/downloads/
        echo During install, CHECK THE BOX: "Add python.exe to PATH"
        echo Then close and re-open this window, and run install.bat again.
        goto :finish_fail
    )
    echo.
    echo Re-checking for Python after installation...
    call :find_python
    if errorlevel 1 (
        echo [ERROR] Python still not found after installation.
        echo Close and re-open this command window (so PATH picks up the new Python),
        echo then re-run install.bat.
        goto :finish_fail
    )
)

echo Found Python via: %PY_CMD%
%PY_CMD% --version
echo.

REM ------------------------------------------------------------- 3. Check for Visual Studio Build Tools
echo [3/7] Checking for Visual Studio C++ Build Tools...
call :check_vs_buildtools
echo.

REM ------------------------------------------------------------- 4. Virtual env
echo [4/7] Setting up virtual environment (.venv)...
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
        rmdir /s /q "%VENV_DIR%" 2>nul
    )
    echo Creating virtual environment in .venv ...
    %PY_CMD% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo.
        echo [WARNING] Standard venv creation failed. Trying with --copies...
        rmdir /s /q "%VENV_DIR%" 2>nul
        %PY_CMD% -m venv --copies "%VENV_DIR%"
        if errorlevel 1 goto :venv_failed
    )
    echo Virtual environment created.
) else (
    echo Reusing existing virtual environment: .venv
)
echo.

REM ------------------------------------------------------------- 5. Upgrade pip
echo [5/7] Upgrading pip ...
call :pip_install_upgrade
if errorlevel 1 goto :pip_failed
echo.

REM ------------------------------------------------------------- 6. Install dependencies
echo [6/7] Installing AnneliTrack dependencies - this can take a few minutes...
call :pip_install_req
if errorlevel 1 goto :pip_failed
call :pip_install_editable
if errorlevel 1 goto :pip_failed
call :pip_fix_pyqt6
if errorlevel 1 goto :pip_failed
echo Dependencies installed.
echo.

REM ------------------------------------------------------------- 7. Verify
echo [7/7] Verifying installation ...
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
REM Try py launcher with specific versions (newest first)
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
if not defined PY_CMD (
    python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python3"
)
REM Check common installation paths
if not defined PY_CMD (
    for %%P in (
        "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
        "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
        "%ProgramFiles%\Python313\python.exe"
        "%ProgramFiles%\Python312\python.exe"
        "%ProgramFiles%\Python311\python.exe"
        "%ProgramFiles%\Python310\python.exe"
        "%ProgramFiles(x86)%\Python313\python.exe"
        "%ProgramFiles(x86)%\Python312\python.exe"
        "%ProgramFiles(x86)%\Python311\python.exe"
        "%ProgramFiles(x86)%\Python310\python.exe"
    ) do (
        if not defined PY_CMD (
            if exist "%%P" (
                "%%P" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
                if not errorlevel 1 set "PY_CMD=%%P"
            )
        )
    )
)
if defined PY_CMD exit /b 0
exit /b 1

:install_python
echo.
echo Attempting to install Python %RECOMMENDED_PY_VER% automatically...
echo.

REM Method 1: winget (Windows 10 1709+, Windows 11)
where winget >nul 2>&1
if not errorlevel 1 (
    echo [1/4] Trying winget...
    winget install Python.Python.3.12 --accept-package-agreements --accept-source-agreements --silent
    if not errorlevel 1 (
        echo winget installation succeeded.
        exit /b 0
    )
    echo winget failed or was cancelled. Trying next method...
)

REM Method 2: chocolatey
where choco >nul 2>&1
if not errorlevel 1 (
    echo [2/4] Trying chocolatey...
    choco install python --version=3.12 -y
    if not errorlevel 1 (
        echo Chocolatey installation succeeded.
        exit /b 0
    )
    echo Chocolatey failed. Trying next method...
)

REM Method 3: scoop
where scoop >nul 2>&1
if not errorlevel 1 (
    echo [3/4] Trying scoop...
    scoop install python
    if not errorlevel 1 (
        echo Scoop installation succeeded.
        exit /b 0
    )
    echo Scoop failed. Trying next method...
)

REM Method 4: Direct download from python.org
echo [4/4] Trying direct download from python.org...
call :download_and_install_python
if errorlevel 1 (
    echo All automatic installation methods failed.
    exit /b 1
)
exit /b 0

:download_and_install_python
set "PY_URL=https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe"
set "PY_INSTALLER=%TEMP%\python-3.12.7-amd64.exe"

echo Downloading Python 3.12.7 installer...
powershell -NoProfile -Command "try { Invoke-WebRequest -Uri '%PY_URL%' -OutFile '%PY_INSTALLER%' -UseBasicParsing; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    echo [ERROR] Failed to download Python installer. Check internet connection.
    exit /b 1
)

echo Installing Python silently (this may take a few minutes)...
echo The installer will run with: /quiet InstallAllUsers=1 PrependPath=1 Include_test=0
start /wait "" "%PY_INSTALLER%" /quiet InstallAllUsers=1 PrependPath=1 Include_test=0
if errorlevel 1 (
    echo [ERROR] Python installer returned an error.
    echo You may need to run the installer manually: %PY_INSTALLER%
    exit /b 1
)

echo Python installation completed.
REM Clean up installer
del "%PY_INSTALLER%" 2>nul
exit /b 0

:check_vs_buildtools
echo Checking for Visual Studio Build Tools (for C++ extensions)...
REM Check for VS Build Tools via vswhere - simplified approach
where vswhere >nul 2>&1
if errorlevel 1 (
    echo vswhere not found. Visual Studio Build Tools detection skipped.
    echo If pip install fails with "Microsoft Visual C++ 14.0 or greater is required",
    echo install Visual Studio Build Tools 2022 from https://visualstudio.microsoft.com/downloads/
    goto :vsbt_done
)

REM Use a temp file to capture vswhere output to avoid FOR loop issues
set "VSBT_PATH="
vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath > "%TEMP%\vswhere_out.txt" 2>nul
if exist "%TEMP%\vswhere_out.txt" (
    set /p VSBT_PATH= < "%TEMP%\vswhere_out.txt"
    del "%TEMP%\vswhere_out.txt"
)

if defined VSBT_PATH (
    if exist "%VSBT_PATH%" (
        echo Found Visual Studio Build Tools at: %VSBT_PATH%
        goto :vsbt_done
    )
)

echo.
echo WARNING: Visual Studio C++ Build Tools not found.
echo Some Python packages (like certain wheels) may require C++ compilation.
echo If pip install fails with "Microsoft Visual C++ 14.0 or greater is required",
echo you have these options:
echo.
echo   Option 1 (Recommended): Install "Visual Studio Build Tools 2022"
echo     - Download from: https://visualstudio.microsoft.com/downloads/
echo     - Scroll to "Tools for Visual Studio 2022" -> "Build Tools for Visual Studio 2022"
echo     - Run installer, select "Desktop development with C++" workload
echo     - This is free and lightweight (~5-10 GB)
echo.
echo   Option 2: Install full Visual Studio Community 2022
echo     - Select "Desktop development with C++" workload during install
echo.
echo   Option 3: Try pip install with --only-binary :all: to avoid compilation
echo     (this script already uses pre-built wheels where possible)
echo.
echo You can continue without it - most AnneliTrack dependencies have Windows wheels.
echo If installation fails later, install Build Tools and re-run install.bat.
echo.
pause

:vsbt_done
exit /b 0

:pip_install_upgrade
REM Upgrade pip with trusted-host fallback
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 (
    echo.
    echo WARNING: pip upgrade failed. Retrying with --trusted-host...
    "%VENV_PY%" -m pip install %PY_PIP_ARGS% --upgrade pip
    if errorlevel 1 (
        echo.
        echo [ERROR] pip upgrade failed even with --trusted-host.
        echo Check your internet connection, system clock, and antivirus.
        exit /b 1
    )
)
exit /b 0

:pip_install_req
REM Install requirements.txt with trusted-host fallback
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo WARNING: pip install failed. Retrying with --trusted-host...
    "%VENV_PY%" -m pip install %PY_PIP_ARGS% -r requirements.txt
    if errorlevel 1 (
        echo.
        echo [ERROR] pip install failed even with --trusted-host.
        echo Check your internet connection, system clock, and antivirus.
        exit /b 1
    )
)
exit /b 0

:pip_install_editable
REM Install editable package with trusted-host fallback
"%VENV_PY%" -m pip install -e ".[gui]"
if errorlevel 1 (
    echo.
    echo WARNING: pip install -e failed. Retrying with --trusted-host...
    "%VENV_PY%" -m pip install %PY_PIP_ARGS% -e ".[gui]"
    if errorlevel 1 (
        echo.
        echo [ERROR] pip install -e failed even with --trusted-host.
        echo Check your internet connection, system clock, and antivirus.
        exit /b 1
    )
)
exit /b 0

:pip_fix_pyqt6
REM Ensure matching PyQt6 versions (6.5.x) for Windows DLL compatibility
echo Ensuring compatible PyQt6 versions...
"%VENV_PY%" -m pip install PyQt6==6.5.3 PyQt6-Qt6==6.5.3 PyQt6-sip==13.6.0 --force-reinstall
if errorlevel 1 (
    echo.
    echo WARNING: PyQt6 version fix failed. Retrying with --trusted-host...
    "%VENV_PY%" -m pip install %PY_PIP_ARGS% PyQt6==6.5.3 PyQt6-Qt6==6.5.3 PyQt6-sip==13.6.0 --force-reinstall
    if errorlevel 1 (
        echo.
        echo [ERROR] PyQt6 version fix failed even with --trusted-host.
        exit /b 1
    )
)
exit /b 0

REM ============================================================== Failures

:venv_failed
echo [ERROR] Creating the virtual environment failed.
echo Try again, and make sure no antivirus is blocking the .venv folder.
echo If in doubt, delete the .venv folder and run install.bat again.
goto :finish_fail

:pip_failed
echo [ERROR] Installing packages with pip failed.
echo Common fixes:
echo   - Sync your clock: run "w32tm /resync" as Administrator
echo   - Check internet connection
echo   - Temporarily exclude this folder from antivirus
echo   - If you see "Microsoft Visual C++ 14.0 or greater is required",
echo     install Visual Studio Build Tools (see step 3 output) and re-run.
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