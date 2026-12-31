@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

echo ================================================================
echo   Сборка EXE журнала радиосвязей UD6AUO V2.21.0
echo ================================================================
echo.

REM Проверяем Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ОШИБКА: Python не найден. Убедитесь, что Python установлен.
    pause
    exit /b 1
)

REM Проверяем PyInstaller
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Устанавливаю PyInstaller...
    pip install pyinstaller pyserial
)

echo Введите заметки об этой версии (пусто для авто):
set /p NOTES="Заметки: "
echo.

REM Запускаем сборку
echo === Шаг 1/3: Сборка onedir через PyInstaller ===
python -m PyInstaller --noconfirm --clean radio_log.spec
if errorlevel 1 (
    echo.
    echo ОШИБКА: Сборка PyInstaller не удалась!
    pause
    exit /b 1
)
echo.

echo === Шаг 2/3: Сборка переходного EXE-моста ===
python -m PyInstaller --noconfirm --clean radio_log_bridge.spec
if errorlevel 1 (
    echo.
    echo ОШИБКА: Сборка EXE-моста не удалась!
    pause
    exit /b 1
)
echo.

echo === Шаг 3/3: Архив и генерация version.json ===
python generate_version_json.py "%NOTES%"
if errorlevel 1 (
    echo.
    echo ВНИМАНИЕ: version.json не сгенерирован (возможно, dist/ пуст).
    echo Проверьте папку dist\ вручную.
    pause
    exit /b 1
)

echo.
echo ================================================================
echo   Готово!
echo ================================================================
echo.
echo Проверьте файлы в папке dist\:
dir /b "dist\UD6AUO_V*_bridge.exe" "dist\UD6AUO_V*.zip" dist\version.json 2>nul
echo.
echo Для загрузки на Яндекс.Диск:
echo   1. Откройте: https://disk.yandex.ru/d/_m8COmF1I2e2rA
echo   2. Перетащите EXE-мост, UD6AUO_V*.zip и version.json
echo.
pause
