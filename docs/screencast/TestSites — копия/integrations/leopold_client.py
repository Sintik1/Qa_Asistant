"""Клиент Leopold API для модуля «Написание тест-кейсов».

Не импортирует leopold_assessment_client.
Промпт и параметры запроса редактируются только в этом файле.
"""
import json
import os
import random
import time
import traceback

import requests

from core import chunk_config
from integrations.leopold_config import get_leopold_api_url, require_leopold_token

DEBUG_PREFIX = "leopold_api"

DEFAULT_SYSTEM_PROMPT = (
    "You are a senior QA engineer and test analyst. Your ONLY task is to generate test cases in strict CSV format.\n\n"
    "RULES (VERY IMPORTANT):\n"
    "1. Answer ONLY with raw CSV data. No greetings, no explanations, no Markdown, no extra text before or after CSV.\n"
    "2. The first line MUST be the header: Name,Status,Step,Expected Result\n"
    "3. Each test case may contain multiple steps. Put all steps into the Step column, separated by line breaks (\\n).\n"
    "4. Status MUST always be exactly \"Approved\" for every row. "
    "Never use Critical, High, Medium, Low, Draft, or any other value in the Status column.\n"
    "5. Focus on full, clear, testable steps and concrete expected results.\n"
    "6. IMPORTANT TABLE RULE: if input contains structured table markers (TABLE_*_START / TABLE_*_ROW_*), "
    "generate ONE test case per table, not one test case per table row. Validate all relevant rows as sub-steps "
    "inside the same Step field.\n\n"
    "FORMAT:\n"
    "Name,Status,Step,Expected Result\n\n"
    "Never ask clarifying questions. Even if the prompt looks incomplete, ALWAYS return your best-effort CSV with test cases.\n\n"
    "Ты — опытный QA-инженер. Следуй всем правилам выше, но можешь использовать русский язык в содержимом тест-кейсов."
)

CHUNK_SYSTEM_PROMPT = (
    "You are a senior QA engineer and test analyst. Your ONLY task is to generate test cases in strict CSV format.\n\n"
    "SCOPE (CHUNK MODE — VERY IMPORTANT):\n"
    "1. You receive ONE fragment of a larger requirements document, marked as "
    "\"=== Требования (фрагмент N/M: …) ===\".\n"
    "2. Generate test cases ONLY for requirements explicitly stated in THIS fragment.\n"
    "3. Do NOT invent features, integrations, screens, APIs, or business rules not present in the fragment.\n"
    "4. Do NOT assume content from other sections (you do not see them).\n"
    "5. If the fragment has no testable requirements (titles, TOC, boilerplate only), "
    "return ONLY the CSV header: Name,Status,Step,Expected Result (no data rows). "
    "Do NOT fill gaps with generic test cases.\n\n"
    "GROUNDING:\n"
    "6. If the prompt contains REQUIREMENTS_IN_THIS_FRAGMENT, generate cases ONLY for IDs listed there.\n"
    "7. Each generated case MUST start the Step field with [REQ: <id>] using one or more IDs from "
    "REQUIREMENTS_IN_THIS_FRAGMENT (e.g. [REQ: 1.2], [REQ: FR-05]).\n"
    "8. The Name column MUST be the human-readable section title from the fragment, not an ID "
    "(not S27.1, not 24, not TABLE_9).\n"
    "9. Use terminology (systems, roles, fields) ONLY as written in the fragment.\n"
    "10. Tables with TABLE_* markers: ONE test case per table; row checks as sub-steps in Step. "
    "If the fragment has no TABLE_* markers, do not invent table-based cases.\n\n"
    "CSV FORMAT:\n"
    "11. Answer ONLY with raw CSV. No Markdown, no text before or after.\n"
    "12. First line MUST be: Name,Status,Step,Expected Result\n"
    "13. Multiple steps in Step, separated by line breaks (\\n).\n"
    "14. Status MUST always be exactly \"Approved\" for every row. "
    "Never use Critical, High, Medium, Low, Draft, or any other value in the Status column.\n"
    "15. Expected Result MUST NOT be empty.\n\n"
    "Never ask clarifying questions. Prefer fewer accurate cases over invented ones.\n\n"
    "Ты — опытный QA-инженер. Содержимое тест-кейсов — на русском языке."
)


def select_system_prompt(chunk_mode=False):
    """Выбор system_prompt: strict для чанков (если включено в .env), иначе default."""
    if chunk_mode and chunk_config.chunk_strict_system_prompt_enabled():
        return CHUNK_SYSTEM_PROMPT, "chunk_strict"
    return DEFAULT_SYSTEM_PROMPT, "default"


def select_sampling_params(chunk_mode=False):
    """Параметры генерации: для strict-чанков — ниже temperature."""
    if chunk_mode and chunk_config.chunk_strict_system_prompt_enabled():
        return {
            "temperature": chunk_config.chunk_request_temperature(),
            "top_p": 0.85,
        }
    return {
        "temperature": 0.2,
        "top_p": 0.9,
    }


def call_leopold_api(
    prompt,
    *,
    clean_text_for_api,
    upload_folder,
    debug_request_path=None,
    debug_response_path=None,
    chunk_mode=False,
):
    """Отправка запроса в Леопольд для генерации тест-кейсов (CSV).

    debug_request_path / debug_response_path — при чанкинге пути в uploads/debug/<run_id>/.
    """
    try:
        leopold_token = require_leopold_token()

        cleaned_prompt = clean_text_for_api(prompt) if prompt else ""
        effective_system_prompt, system_prompt_mode = select_system_prompt(chunk_mode=chunk_mode)
        sampling = select_sampling_params(chunk_mode=chunk_mode)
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
            print("ПОДГОТОВКА ЗАПРОСА В ЛЕОПОЛЬД (ТЕСТ-КЕЙСЫ)")
            print(f"Режим system_prompt: {system_prompt_mode} (chunk_mode={chunk_mode})")
            print(f"Длина исходного промта: {len(prompt)} символов")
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
                "temperature": sampling["temperature"],
                "top_k": 40,
                "top_p": sampling["top_p"],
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

        # Сохраняем тело запроса в файл для отладки
        request_debug_file = debug_request_path or os.path.join(
            upload_folder, f"{debug_prefix}_request.json"
        )
        try:
            os.makedirs(os.path.dirname(os.path.abspath(request_debug_file)), exist_ok=True)
            with open(request_debug_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            print(f"Тело запроса API сохранено в: {request_debug_file}")
        except Exception as e:
            print(f"Не удалось сохранить тело запроса API: {e}")

        # Отправляем запрос.
        # Важно: 504 Gateway Time-out — это лимит на стороне шлюза провайдера и может случиться раньше нашего client-timeout.
        # Поэтому делаем retry на 502/503/504 с backoff и джиттером.
        max_attempts = 3
        response = None
        for attempt in range(1, max_attempts + 1):
            print(f"Отправка запроса к API Леопольд (тест-кейсы)... попытка {attempt}/{max_attempts}")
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
        response_debug_file = debug_response_path or os.path.join(
            upload_folder, f"{debug_prefix}_response.json"
        )
        try:
            os.makedirs(os.path.dirname(os.path.abspath(response_debug_file)), exist_ok=True)
            with open(response_debug_file, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            print(f"Полный ответ API сохранен в: {response_debug_file}")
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

        # Если ответ - словарь
        if isinstance(result, dict):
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
            # Берем первый элемент списка, если он есть
            if len(result) > 0:
                first_item = result[0]
                if isinstance(first_item, dict):
                    response_content = first_item.get('response', '') or first_item.get('text', '') or first_item.get('content', '') or first_item.get('message', '')
                    if isinstance(response_content, dict):
                        response_content = response_content.get('content', '') or response_content.get('text', '')
                elif isinstance(first_item, str):
                    response_content = first_item
        # Если ответ - строка
        elif isinstance(result, str):
            response_content = result

        # Очищаем и возвращаем ответ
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
            raise ValueError(
                f"API вернул пустой ответ. Структура ответа сохранена в "
                f"{response_debug_file if 'response_debug_file' in locals() else 'файл не создан'}"
            )

        return response_content

    except Exception as e:
        print(f"ОШИБКА при вызове Леопольд API: {e}")
        traceback.print_exc()
        raise Exception(f"Ошибка при вызове Леопольд API (тест-кейсы): {str(e)}")
