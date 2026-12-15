@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title AnneliTrack

set "VENV_PY=.venv\Scripts\python.exe"
if not exist "%VENV_PY%" goto :not_installed

if "%~1"=="-h" goto :help
if "%~1"=="--help" goto :help
if "%~1"=="help" goto :help

if "%~1"=="cli" goto :cli
if "%~1"=="--cli" goto :cli
if "%~1"=="gui" goto :gui
if "%~1"=="" goto :gui_default

"%VENV_PY%" -m annelitrack %*
set "EXITCODE=%ERRORLEVEL%"
goto :finish

:cli
shift
"%VENV_PY%" -m annelitrack %*
set "EXITCODE=%ERRORLEVEL%"
goto :finish

:gui
shift
"%VENV_PY%" -m annelitrack.gui %*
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
pause
set "EXITCODE=1"
goto :finish

:finish
if not "%EXITCODE%"=="0" (
    echo.
    echo AnneliTrack exited with error code %EXITCODE%. See the message above.
    pause
)
exit /b %EXITCODE%
