# Скрипт установки зависимостей для PowerShell
Write-Host "Установка зависимостей для проекта..." -ForegroundColor Green
Write-Host ""

Write-Host "Шаг 1: Обновление pip, setuptools и wheel..." -ForegroundColor Yellow
python -m pip install --upgrade pip setuptools wheel
if ($LASTEXITCODE -ne 0) {
    Write-Host "Ошибка при обновлении pip/setuptools/wheel" -ForegroundColor Red
    pause
    exit 1
}

Write-Host ""
Write-Host "Шаг 2: Установка зависимостей из requirements.txt..." -ForegroundColor Yellow
python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "Ошибка при установке зависимостей" -ForegroundColor Red
    pause
    exit 1
}

Write-Host ""
Write-Host "Установка завершена успешно!" -ForegroundColor Green
pause
