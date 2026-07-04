@echo off
REM STM32 Memory Map Visualizer Launcher (Windows)
REM Double-click this file to launch the GUI.
REM
REM You can also drag a .map file onto this .bat file,
REM or run from command line:
REM   run.bat path\to\file.map
REM   run.bat path\to\file.map --htm path\to\file.htm

cd /d "%~dp0"

REM Try python, then python3
where python >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    if "%~1"=="" (
        python parse_map.py
    ) else (
        python parse_map.py %*
    )
    pause
    exit /b 0
)

where python3 >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    if "%~1"=="" (
        python3 parse_map.py
    ) else (
        python3 parse_map.py %*
    )
    pause
    exit /b 0
)

echo ================================================
echo  Error: Python not found!
echo  Please install Python 3 from python.org
echo ================================================
pause
exit /b 1
