"""Клиент Leopold API для модуля «Предоценка требований».

Полная копия структуры leopold_client.py — модули не зависят друг от друга.
Промпт и параметры запроса редактируются только в этом файле.
"""
import json
import os
import random
import time
import traceback

import requests

from integrations.leopold_config import get_leopold_api_url, require_leopold_token

DEBUG_PREFIX = "leopold_api_assessment"

ASSESSMENT_SYSTEM_PROMPT = (
    "Ты — опытный QA-аналитик и инженер по требованиям. "
    "Твоя задача — провести предоценку документа требований перед тестированием.\n\n"
    "ПРАВИЛА:\n"
    "1. Отвечай ТОЛЬКО валидным JSON. Без Markdown, без приветствий, без текста до или после JSON.\n"
    "2. Все текстовые поля анализа пиши на русском языке (кроме имён ключей JSON).\n"
    "3. Документ может быть на русском или английском — анализируй как есть, ответ на русском.\n"
    "4. Будь конкретен: указывай фрагменты требований или разделы при описании проблем.\n"
    "5. Оцени трудозатраты на тестирование в рабочих днях с учётом сложности, интеграций и рисков.\n"
    "6. Поле time_estimate ОБЯЗАТЕЛЬНО: заполни breakdown минимум из 2–5 строк с ненулевыми days, "
    "рассчитай total_days как сумму breakdown, total_with_buffer_days = total_days * 1.3.\n"
    "7. Не задавай уточняющих вопросов — дай лучший возможный анализ даже при неполном документе.\n\n"
    "СХЕМА JSON (имена ключей сохраняй на английском):\n"
    "{\n"
    '  "summary": "string — краткий итог анализа",\n'
    '  "language_detected": "ru|en|mixed",\n'
    '  "issues": {\n'
    '    "unclear": [{"ref": "string", "text": "string", "recommendation": "string"}],\n'
    '    "incomplete": [{"ref": "string", "text": "string", "recommendation": "string"}],\n'
    '    "duplicates": [{"ref": "string", "text": "string", "recommendation": "string"}],\n'
    '    "missing": [{"ref": "string", "text": "string", "recommendation": "string"}],\n'
    '    "contradictions": [{"ref": "string", "text": "string", "recommendation": "string"}]\n'
    "  },\n"
    '  "classification": {\n'
    '    "functional": [{"id": "string", "title": "string", "description": "string"}],\n'
    '    "non_functional": [{"id": "string", "title": "string", "description": "string"}]\n'
    "  },\n"
    '  "time_estimate": {\n'
    '    "breakdown": [{"area": "string", "days": number, "complexity": "low|medium|high", "notes": "string"}],\n'
    '    "total_days": number,\n'
    '    "buffer_percent": 30,\n'
    '    "total_with_buffer_days": number\n'
    "  }\n"
    "}"
)


def build_assessment_prompt(document_text, language="auto"):
    """Собирает полный user prompt: шаблон + текст требований."""
    lang_hint = {
        "auto": "Определи язык документа автоматически (ru/en/mixed) и укажи в language_detected.",
        "ru": "Документ на русском языке.",
        "en": "Документ на английском языке, но поля анализа в ответе — на русском.",
    }.get(language, "Определи язык документа автоматически (ru/en/mixed).")

    document_text = str(document_text or "").strip()

    return (
        "=== ЗАДАЧА: ПРЕДОЦЕНКА ТРЕБОВАНИЙ ===\n"
        f"{lang_hint}\n\n"
        "Проанализируй документ требований ниже и верни JSON строго по схеме из system prompt.\n"
        "Проверь:\n"
        "- неясные формулировки;\n"
        "- полноту и согласованность;\n"
        "- дубли и пропуски;\n"
        "- противоречия и ошибки;\n"
        "- классификацию на функциональные и нефункциональные требования;\n"
        "- оценку времени тестирования в рабочих днях + 30% запас.\n\n"
        "=== ДОКУМЕНТ ТРЕБОВАНИЙ ===\n"
        f"{document_text}\n"
        "=== КОНЕЦ ДОКУМЕНТА ==="
    )


def call_leopold_assessment_api(
    document_text,
    *,
    language="auto",
    clean_text_for_api,
    upload_folder,
):
    """Собирает промпт с текстом требований и отправляет запрос в Леопольд."""
    try:
        leopold_token = require_leopold_token()

        full_prompt = build_assessment_prompt(document_text, language=language)
        cleaned_prompt = clean_text_for_api(full_prompt) if full_prompt else ""
        effective_system_prompt = ASSESSMENT_SYSTEM_PROMPT
        debug_prefix = DEBUG_PREFIX

        url = get_leopold_api_url()

        # Заголовки запроса
        headers = {
            "Authorization": f"Bearer {leopold_token}",
            "Content-Type": "application/json"
        }

        # Логируем промт перед отправкой
        try:
            print("=" * 80)
            print("ПОДГОТОВКА ЗАПРОСА В ЛЕОПОЛЬД (ПРЕДОЦЕНКА ТРЕБОВАНИЙ)")
            print(f"Длина исходного промта: {len(full_prompt)} символов")
            print(f"Длина очищенного промта: {len(cleaned_prompt)} символов")
            print(f"Первые 10000 символов очищенного промта:\n{cleaned_prompt[:10000]}")
            print("=" * 80)
        except Exception as log_err:
            print(f"Не удалось залогировать промт перед отправкой: {log_err}")

        payload = {
            "uuid": "00000000-0000-0000-0000-000000000000",
            "chat": {
                "model": "Qwen/Qwen2.5-72B-Instruct",
                "contents": [
                    {
                        "type": "text",
                        "text": cleaned_prompt,
                        "isUrl": True,
                        "isAudioAsUrl": True,
                        "idFile": 12321,
                        "fileName": "prompt.txt",
                        "image_url": {
                            "url": "",
                            "detail": "auto"
                        },
                        "audio_url": {
                            "url": ""
                        },
                        "input_audio": {
                            "data": "",
                            "format": ""
                        }
                    }
                ],
                "message_template": "<s>{role}\n{content}</s>",
                "response_template": "<s>bot\n",
                "system_prompt": effective_system_prompt,
                # Большие ответы чаще упираются в лимит gateway на стороне провайдера и приводят к 504 через 10–15 минут
                "max_new_tokens": 15000,
                "no_repeat_ngram_size": 15,
                "repetition_penalty": 1.1,
                "temperature": 0.2,
                "top_k": 40,
                "top_p": 0.9,
                "chat_history": [
                    {
                        "role": "user",
                        "content": cleaned_prompt,
                        "contents": [
                            {
                                "type": "text",
                                "text": "string",
                                "isUrl": True,
                                "isAudioAsUrl": True,
                                "idFile": 1073741824,
                                "fileName": "string",
                                "image_url": {
                                    "url": "string",
                                    "detail": "auto"
                                },
                                "audio_url": {
                                    "url": "string"
                                },
                                "input_audio": {
                                    "data": "string",
                                    "format": "string"
                                }
                            }
                        ]
                    }
                ]
            }
        }

        # Сохраняем тело запроса в файл для отладки (без токена, т.к. токен только в headers)
        try:
            os.makedirs(upload_folder, exist_ok=True)
            request_debug_file = os.path.join(upload_folder, f'{debug_prefix}_request.json')
            with open(request_debug_file, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            print(f"Тело запроса API сохранено в: {request_debug_file} (токен не сохраняется, т.к. headers - отдельная переменная)")
        except Exception as e:
            print(f"Не удалось сохранить тело запроса API: {e}")

        # Отправляем запрос.
        # Важно: 504 Gateway Time-out — это лимит на стороне шлюза провайдера и может случиться раньше нашего client-timeout.
        # Поэтому делаем retry на 502/503/504 с backoff и джиттером.
        max_attempts = 3
        response = None
        for attempt in range(1, max_attempts + 1):
            print(f"Отправка запроса к API Леопольд (предоценка)... попытка {attempt}/{max_attempts}")
            try:
                # (connect_timeout, read_timeout)
                response = requests.post(url, headers=headers, json=payload, timeout=(30, 2400))
                response.raise_for_status()
                break
            except requests.exceptions.HTTPError as http_err:
                status = getattr(http_err.response, "status_code", None)
                if status in (502, 503, 504) and attempt < max_attempts:
                    sleep_s = min(30, 2 ** attempt) + random.random()
                    print(f"Gateway error {status}. Повтор через {sleep_s:.1f}s...")
                    time.sleep(sleep_s)
                    continue
                raise
            except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectTimeout):
                if attempt < max_attempts:
                    sleep_s = min(30, 2 ** attempt) + random.random()
                    print(f"Timeout error. Повтор через {sleep_s:.1f}s...")
                    time.sleep(sleep_s)
                    continue
                raise

        print(f"Получен ответ от API, статус код: {response.status_code}")

        # Извлекаем текст ответа
        result = response.json()

        # Сохраняем полный ответ в файл для отладки
        try:
            os.makedirs(upload_folder, exist_ok=True)
            debug_file = os.path.join(upload_folder, f'{debug_prefix}_response.json')
            with open(debug_file, 'w', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            print(f"Полный ответ API сохранен в: {debug_file}")
        except Exception as e:
            print(f"Не удалось сохранить ответ API: {e}")

        # Детальное логирование структуры ответа
        print(f"Тип ответа: {type(result)}")
        if isinstance(result, dict):
            print(f"Ключи в ответе: {list(result.keys())}")
        elif isinstance(result, list):
            print(f"Длина списка: {len(result)}")
            if len(result) > 0:
                print(f"Тип первого элемента: {type(result[0])}")

        # Обрабатываем разные форматы ответа
        response_content = ''

        if isinstance(result, dict) and isinstance(result.get("analysis"), dict):
            response_content = result

        # Если ответ - словарь
        if isinstance(result, dict) and not response_content:
            # Пробуем разные возможные ключи
            if 'response' in result:
                response_content = result.get('response', '')
                if isinstance(response_content, dict):
                    # Если response - словарь, пробуем извлечь текст из него
                    response_content = response_content.get('text', '') or response_content.get('content', '') or str(response_content)
            elif 'text' in result:
                response_content = result.get('text', '')
            elif 'content' in result:
                response_content = result.get('content', '')
            elif 'message' in result:
                message = result.get('message', {})
                if isinstance(message, dict):
                    response_content = message.get('content', '') or message.get('text', '')
                elif isinstance(message, str):
                    response_content = message
            elif 'choices' in result:
                # Если есть choices (как в некоторых API)
                choices = result.get('choices', [])
                if choices and isinstance(choices, list) and len(choices) > 0:
                    first_choice = choices[0]
                    if isinstance(first_choice, dict):
                        response_content = first_choice.get('message', {}).get('content', '') or first_choice.get('text', '') or first_choice.get('content', '')
            elif 'data' in result:
                data = result.get('data', {})
                if isinstance(data, dict):
                    response_content = data.get('response', '') or data.get('text', '') or data.get('content', '')
                elif isinstance(data, str):
                    response_content = data

            # Если все еще пусто, пробуем найти любой строковый ключ
            if not response_content:
                for key, value in result.items():
                    if isinstance(value, str) and value.strip():
                        response_content = value
                        print(f"Найден текст в ключе '{key}'")
                        break
                    elif isinstance(value, dict) and ('text' in value or 'content' in value or 'response' in value):
                        response_content = value.get('text', '') or value.get('content', '') or value.get('response', '')
                        if response_content:
                            print(f"Найден текст в вложенном ключе '{key}'")
                            break
        # Если ответ - список
        elif isinstance(result, list):
            if len(result) > 0:
                first_item = result[0]
                if isinstance(first_item, dict):
                    if isinstance(first_item.get("analysis"), dict) or "language_detected" in first_item:
                        return first_item
                    response_content = (
                        first_item.get("response", "")
                        or first_item.get("text", "")
                        or first_item.get("content", "")
                        or first_item.get("message", "")
                    )
                    if isinstance(response_content, dict):
                        response_content = response_content.get('content', '') or response_content.get('text', '')
                elif isinstance(first_item, str):
                    response_content = first_item
        # Если ответ - строка
        elif isinstance(result, str):
            response_content = result

        # Очищаем и возвращаем ответ
        if isinstance(response_content, dict):
            return response_content
        if isinstance(response_content, str):
            response_content = response_content.strip()
        else:
            # Если response_content не строка, преобразуем в строку
            response_content = str(response_content).strip() if response_content else ''

        print(f"Leopold API вернул ответ, тип результата: {type(result)}, длина: {len(response_content) if response_content else 0} символов")
        if response_content:
            print(f"Первые 200 символов ответа: {response_content[:200]}")
        else:
            print("ВНИМАНИЕ: Пустой ответ от API.")
            print(f"Полный ответ (первые 1000 символов): {str(result)[:1000]}")
            # Если ответ пустой, но есть структура, выводим её полностью
            if isinstance(result, dict):
                print(f"Структура ответа: {json.dumps(result, ensure_ascii=False, indent=2)[:2000]}")

        if not response_content:
            raise ValueError(f"API вернул пустой ответ. Структура ответа сохранена в {debug_file if 'debug_file' in locals() else 'файл не создан'}")

        return response_content

    except Exception as e:
        print(f"ОШИБКА при вызове Леопольд API: {e}")
        traceback.print_exc()
        raise Exception(f"Ошибка при вызове Леопольд API (предоценка): {str(e)}")
