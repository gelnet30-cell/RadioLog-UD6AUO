@echo off
chcp 65001 >nul
title UD6AUO Logbook
cd /d "%~dp0"

REM 1. Если батник лежит рядом с готовым EXE (портативная сборка) - запускаем его.
if exist "%~dp0Радиолюбительский_журнал_UD6AUO.exe" (
    "%~dp0Радиолюбительский_журнал_UD6AUO.exe" %*
    goto :check
)

REM 2. Явный запрос EXE из dist: run.bat --exe
if /i "%~1"=="--exe" (
    if exist "%~dp0dist\Радиолюбительский_журнал_UD6AUO.exe" (
        shift
        "%~dp0dist\Радиолюбительский_журнал_UD6AUO.exe" %*
        goto :check
    )
    echo EXE not found in dist\
    pause
    exit /b 1
)

REM 3. Исходники: ищем Python, в котором есть tkinter.
call :has_tk "py -3.12" && goto :from_source
call :has_tk "py -3.15" && goto :from_source
call :has_tk "py -3" && goto :from_source
call :has_tk "python" && goto :from_source

REM 4. Нет Python с tkinter - пробуем собранный EXE из dist\.
if exist "%~dp0dist\Радиолюбительский_журнал_UD6AUO.exe" (
    echo Python with Tkinter not found; starting EXE from dist\
    "%~dp0dist\Радиолюбительский_журнал_UD6AUO.exe" %*
    goto :check
)

echo.
echo Cannot start UD6AUO Logbook:
echo   - no Python with Tkinter found;
echo   - no EXE found next to this .bat or in dist\.
echo Install Python 3.9+ with Tkinter, or run build.bat.
echo.
pause
exit /b 1

:from_source
%PY% radio_log.py %*
goto :check

:has_tk
set "PY=%~1"
%PY% -c "import tkinter" >nul 2>nul
if errorlevel 1 (
    set "PY="
    exit /b 1
)
exit /b 0

:check
if errorlevel 1 (
    echo.
    echo UD6AUO Logbook exited with an error.
    pause
)
exit /b 0
