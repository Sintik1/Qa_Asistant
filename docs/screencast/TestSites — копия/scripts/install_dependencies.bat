@echo off
echo Установка зависимостей для проекта...
echo.

echo Шаг 1: Обновление pip, setuptools и wheel...
python -m pip install --upgrade pip setuptools wheel
if errorlevel 1 (
    echo Ошибка при обновлении pip/setuptools/wheel
    pause
    exit /b 1
)

echo.
echo Шаг 2: Установка зависимостей из requirements.txt...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo Ошибка при установке зависимостей
    pause
    exit /b 1
)

echo.
echo Установка завершена успешно!
pause
