@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    python cli.py
) else (
    py -3.11 cli.py
)

set "spot_exit_code=%errorlevel%"
if not "%spot_exit_code%"=="0" pause
exit /b %spot_exit_code%
