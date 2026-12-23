@echo off
rem Start autodep from this folder without installing anything by hand first.
where python >nul 2>nul
if %ERRORLEVEL% neq 0 (
    echo Python was not found. Install it from https://www.python.org/downloads/
    pause
    exit /b 1
)
python "%~dp0scripts\venv_setup.py" %*
exit /b %ERRORLEVEL%
