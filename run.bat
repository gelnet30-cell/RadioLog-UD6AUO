@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py radio_log.py %*
) else (
    python radio_log.py %*
)
if errorlevel 1 pause
