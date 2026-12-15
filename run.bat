@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title AnneliTrack

set "VENV_PY=.venv\Scripts\python.exe"

if not exist "%VENV_PY%" goto :not_installed

REM Handle help first (before checking for broken venv)
if "%~1"=="-h" goto :help
if "%~1"=="--help" goto :help
if "%~1"=="help" goto :help

REM Quick sanity check - verify venv python works
"%VENV_PY%" -c "import sys; sys.exit(0)" >nul 2>&1
if errorlevel 1 (
    echo.
    echo [WARNING] Virtual environment appears broken or corrupted.
    echo Attempting to repair by re-running installer...
    echo.
    call install.bat
    if errorlevel 1 (
        echo.
        echo [ERROR] Automatic repair failed.
        echo Please delete the .venv folder manually and run install.bat again.
        pause
        exit /b 1
    )
    echo.
    echo Repair successful. Continuing...
    echo.
)

REM Get first argument
set "FIRST_ARG=%~1"
shift

REM Collect remaining arguments
set "REST_ARGS="
:collect_args
if "%~1"=="" goto :args_done
set "REST_ARGS=%REST_ARGS% %~1"
shift
goto :collect_args
:args_done

if "%FIRST_ARG%"=="cli" goto :cli
if "%FIRST_ARG%"=="--cli" goto :cli
if "%FIRST_ARG%"=="gui" goto :gui
if "%FIRST_ARG%"=="" goto :gui_default

"%VENV_PY%" -m annelitrack %FIRST_ARG% %REST_ARGS%
set "EXITCODE=%ERRORLEVEL%"
goto :finish

:cli
"%VENV_PY%" -m annelitrack %REST_ARGS%
set "EXITCODE=%ERRORLEVEL%"
goto :finish

:gui
"%VENV_PY%" -m annelitrack.gui %REST_ARGS%
set "EXITCODE=%ERRORLEVEL%"
goto :finish

:gui_default
"%VENV_PY%" -m annelitrack.gui
set "EXITCODE=%ERRORLEVEL%"
goto :finish

:help
echo AnneliTrack launcher
echo.
echo   run.bat                         Open the GUI (default)
echo   run.bat gui                     Open the GUI
echo   run.bat cli run --config config\experiment.yaml
echo   run.bat run --config config\experiment.yaml
echo   run.bat make-sample --output data\raw_videos\sample_worm.mp4
echo.
echo Any other arguments are passed to the AnneliTrack CLI.
echo.
echo First-time setup: double-click install.bat, then run.bat.
echo.
echo Troubleshooting:
echo   - If GUI won't open: run "run.bat cli run --config config\experiment.yaml"
echo   - If venv is broken: delete .venv folder and run install.bat again
echo   - If Python not found: run install.bat to auto-install Python
exit /b 0

:not_installed
echo.
echo ============================================================
echo  AnneliTrack is not installed yet
echo ============================================================
echo.
echo No .venv folder was found. Please run the installer first:
echo.
echo   1. Double-click  install.bat   (downloads/installs Python if needed,
echo                                  then installs AnneliTrack)
echo   2. Double-click  run.bat       (opens the GUI)
echo.
echo Or from a terminal:
echo   install.bat
echo   run.bat
echo.
echo The installer will automatically:
echo   - Install Python 3.12+ if missing (via winget/chocolatey/scoop/direct download)
echo   - Check for Visual Studio Build Tools (needed for some packages)
echo   - Create virtual environment
echo   - Install all dependencies
echo.
pause
set "EXITCODE=1"
goto :finish

:finish
if not "%EXITCODE%"=="0" (
    echo.
    echo AnneliTrack exited with error code %EXITCODE%. See the message above.
    echo.
    echo Common fixes:
    echo   - Run install.bat again to repair
    echo   - Delete .venv folder and run install.bat
    echo   - Check that your system date/time is correct (affects SSL/pip)
    pause
)
exit /b %EXITCODE%