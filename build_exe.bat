@echo off
chcp 65001 >nul
title STM32 Memory Visualizer - Build .exe
echo.
echo ============================================================
echo   STM32 Memory Visualizer - Build Standalone .exe
echo ============================================================
echo.
echo   This script builds STM32_MemoryViz.exe — a single file
echo   that works WITHOUT Python installed.
echo.
echo   Place the .exe next to your project's Output folder,
echo   double-click, and get an interactive HTML dashboard!
echo.
echo ============================================================
echo.

cd /d "%~dp0"

REM --- Check Python ---
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [FAIL] Python not found!
    echo.
    echo Please install Python 3 from: https://www.python.org/downloads/
    echo IMPORTANT: Check "Add Python to PATH" during installation!
    echo.
    pause
    exit /b 1
)

echo [OK] Python found:
python --version
echo.

REM --- Check/Install PyInstaller ---
python -m pip show pyinstaller >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [INSTALL] Installing PyInstaller...
    python -m pip install pyinstaller
    if %ERRORLEVEL% NEQ 0 (
        echo [FAIL] Could not install PyInstaller.
        echo Try: python -m pip install --user pyinstaller
        pause
        exit /b 1
    )
) else (
    echo [OK] PyInstaller already installed.
)
echo.

REM --- Build ---
echo [BUILD] Creating STM32_MemoryViz.exe ...
echo This takes about 1-2 minutes. Please wait...
echo.

python -m PyInstaller ^
    --onefile ^
    --windowed ^
    --name "STM32_MemoryViz" ^
    --clean ^
    --noconfirm ^
    stm32_viz_standalone.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [FAIL] Build failed!
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   BUILD SUCCESSFUL!
echo ============================================================
echo.
echo   Your .exe file: dist\STM32_MemoryViz.exe
echo.
echo   How to use:
echo     1. Copy STM32_MemoryViz.exe to your STM32 project folder
echo        (same level as the Output folder)
echo     2. Double-click STM32_MemoryViz.exe
echo     3. Dashboard auto-opens in your browser!
echo.
echo   Expected layout:
echo     your_project\
echo     +-- STM32_MemoryViz.exe   ^<-- copy here
echo     +-- Output\               ^<-- Keil build output
echo     |   +-- project.map
echo     |   +-- project.htm
echo     +-- dashboard\            ^<-- generated here
echo.
pause
exit /b 0
