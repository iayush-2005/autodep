@echo off
:: Autodep Windows Launcher
:: This script opens a command prompt window and runs the autodep tool

echo Starting autodep...

:: Check if Python is installed
where python >nul 2>nul
if %ERRORLEVEL% neq 0 (
    echo Python is not installed or not in PATH.
    echo Please install Python from https://www.python.org/downloads/
    pause
    exit /b 1
)

:: Run the launch script
python "%~dp0launch.py"

:: Exit with the same exit code as the Python script
exit /b %ERRORLEVEL%