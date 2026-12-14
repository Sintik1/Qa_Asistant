#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Скрипт для настройки переменных окружения"""

import os

# Создаем файл .env с настройками
env_content = """# Конфигурация для работы с API ИИ
# Выбор провайдера ИИ: 'openai', 'anthropic' или 'yagpt' (Yandex GPT)
AI_PROVIDER=yagpt

# Yandex GPT API (рекомендуется для России и СНГ)
# Получить можно на https://console.cloud.yandex.ru/
YANDEX_API_KEY=
# Yandex Folder ID
# Получите Folder ID в консоли Yandex Cloud: https://console.cloud.yandex.ru/
# Скопируйте ID каталога из настроек
YANDEX_FOLDER_ID=b1g0el0skb82c49jclbt

# OpenAI API ключ (если используете OpenAI)
OPENAI_API_KEY=

# Прокси для OpenAI API (если требуется из-за региональных ограничений)
# Формат: http://proxy-server:port или https://proxy-server:port
# Пример: http://proxy.example.com:8080
# OPENAI_PROXY=

# Anthropic API ключ (если используете Anthropic)
ANTHROPIC_API_KEY=

# Модель ИИ для использования
# Для Yandex GPT: yandexgpt, yandexgpt-lite
# Для OpenAI: gpt-4-turbo-preview, gpt-4, gpt-3.5-turbo
# Для Anthropic: claude-3-opus-20240229, claude-3-sonnet-20240229
AI_MODEL=yandexgpt
"""

try:
    with open('.env', 'w', encoding='utf-8') as f:
        f.write(env_content)
    print("✓ Файл .env успешно создан!")
    print("✓ Провайдер ИИ: Yandex GPT (yagpt)")
    print("⚠ ВАЖНО: Необходимо заполнить YANDEX_API_KEY и YANDEX_FOLDER_ID")
    print("  1. Получите API ключ на https://console.cloud.yandex.ru/")
    print("  2. Создайте каталог и скопируйте Folder ID")
    print("  3. Отредактируйте файл .env и добавьте свои ключи")
except Exception as e:
    print(f"✗ Ошибка при создании файла .env: {e}")
