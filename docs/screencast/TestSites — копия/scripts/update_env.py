#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Скрипт для обновления .env файла с правильным Folder ID"""

import os

# Правильный Folder ID из ошибки
FOLDER_ID = ""
API_KEY = ""

# Содержимое файла .env
env_content = f"""# Конфигурация для работы с Yandex GPT API
AI_PROVIDER=yagpt

# Yandex GPT API ключ
YANDEX_API_KEY={API_KEY}

# Yandex Folder ID
YANDEX_FOLDER_ID={FOLDER_ID}

# Модель Yandex GPT
# yandexgpt - основная модель (рекомендуется)
# yandexgpt-lite - облегченная версия (быстрее и дешевле)
AI_MODEL=yandexgpt

# Другие провайдеры (не используются, но можно заполнить для переключения)
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
"""

try:
    with open('.env', 'w', encoding='utf-8') as f:
        f.write(env_content)
    print("=" * 60)
    print("✓ Файл .env успешно обновлен!")
    print("=" * 60)
    print(f"✓ Провайдер ИИ: Yandex GPT (yagpt)")
    print(f"✓ API ключ: {API_KEY[:20]}...")
    print(f"✓ Folder ID: {FOLDER_ID}")
    print(f"✓ Модель: yandexgpt")
    print("")
    print("Теперь можно запускать приложение:")
    print("  python app.py")
    print("=" * 60)
except Exception as e:
    print(f"✗ Ошибка при обновлении файла .env: {e}")
    print("")
    print("Создайте файл .env вручную со следующим содержимым:")
    print("=" * 60)
    print(f"AI_PROVIDER=yagpt")
    print(f"YANDEX_API_KEY={API_KEY}")
    print(f"YANDEX_FOLDER_ID={FOLDER_ID}")
    print(f"AI_MODEL=yandexgpt")
    print("=" * 60)
