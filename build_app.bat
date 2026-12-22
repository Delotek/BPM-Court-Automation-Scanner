@echo off
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create virtual environment. Ensure Python 3.11+ is installed.
        exit /b 1
    )
)

echo Installing dependencies from requirements.txt...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo Failed to install dependencies.
    exit /b 1
)

echo Injecting build date...
>"bpm_court_autoscan\_build_date.py" echo BUILD_DATE = "%DATE%"
if errorlevel 1 (
    echo Failed to write build date module.
    exit /b 1
)

echo Building BPMCourtAutoScan single executable with PyInstaller...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm BPMCourtAutoScan.spec
if errorlevel 1 (
    echo PyInstaller build failed.
    exit /b 1
)

echo.
echo Build succeeded!
echo Output executable: "%SCRIPT_DIR%dist\BPMCourtAutoScan.exe"
echo This is a single standalone executable - no sibling files required.