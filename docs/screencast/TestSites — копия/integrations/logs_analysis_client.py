"""
Logs Analysis Client — изолированный модуль для анализа логов через API ИИ агента.

Используется в Шаге 2 QA Assistant для отправки логов и получения структурированного анализа.
Безопасность: не логирует секреты, маскирует чувствительные данные в prompt.
"""
from __future__ import annotations
import json
import os
import random
import re
import time
from typing import Dict, Any, Optional
import requests


def _mask_sensitive_data(text: str) -> str:
    """
    Маскирует потенциально чувствительные данные в тексте лога.

    - Пароли, токены, ключи
    - Email-адреса (опционально)
    - Не маскирует структуру лога (время, уровень, модуль)
    """
    if not isinstance(text, str) or not text.strip():
        return ""

    # Паттерны для чувствительных слов
    sensitive_patterns = [
        r'(?i)(password|pass|token|api_key|apikey|secret_key|secret|private_key)\s*[=:]\s*[^\s"\'\n]+',
        r'(?i)(bearer|basic)\s+[\w\-\.]+',
        r'[0-9a-f]{8,}\b',  # UUID/HEX (осторожно — может быть частью лога)
        r'(?<![\w\-])\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![\w\-])',  # IP-адреса (опционально)
    ]

    masked = text
    for pattern in sensitive_patterns:
        masked = re.sub(pattern, '[MASKED]', masked, flags=re.MULTILINE)

    # Альтернатива: простая замена по ключевым словам (если regex не сработает)
    keywords = [
        "password=", "password:", "pass=", "pass:", "token=", "token:", "api_key=",
        "api_key:", "secret=", "secret:", "secret_key=", "secret_key:", "private_key="
    ]
    for kw in keywords:
        masked = masked.replace(kw, kw[:-1] + "[MASKED]")

    return masked


def _validate_input(log_text: str) -> str:
    """
    Валидирует входной текст. Возвращает от-sanitized строку.
    """
    if not isinstance(log_text, str):
        raise TypeError("log_text должен быть строкой")
    if not log_text.strip():
        raise ValueError("log_text не может быть пустым или пробелами")
    cleaned = log_text.strip()
    if len(cleaned) > 50000:  # Ограничение по размеру (50K символов)
        raise ValueError("log_text слишком длинный (>50000 символов)")
    return cleaned


def get_leopold_token() -> str:
    """Получить токен ИИ агента из переменных окружения или raise."""
    token = os.getenv("LEOPOLD_TOKEN")
    if not token:
        raise RuntimeError("LEOPOLD_TOKEN не найден в переменных окружения")
    return token


def get_leopold_api_url() -> str:
    """Получить URL API ИИ агента из переменных окружения или raise."""
    url = os.getenv("LEOPOLD_API_URL")
    if not url:
        raise RuntimeError("LEOPOLD_API_URL не найден в переменных окружения")
    return url


def analyze_log(log_text: str) -> Dict[str, Any]:
    """
    Отправляет лог на анализ в ИИ агент и возвращает результат.

    Параметры:
        log_text (str): Текст лога или описание ошибки.

    Возвращает:
        dict: {
            "success": bool,
            "message": str,
            "analysis": dict | None
        }

    Исключения:
        RuntimeError: Если токен или URL не заданы
        ValueError: Если входные данные невалидны
        ConnectionError: Если API недоступен
    """
    # 1. Валидация
    try:
        cleaned_prompt = _validate_input(log_text)
    except (TypeError, ValueError) as e:
        return {
            "success": False,
            "message": f"Ошибка валидации: {str(e)}",
            "analysis": None
        }

    # 2. Маскирование (безопасность)
    masked_prompt = _mask_sensitive_data(cleaned_prompt)

    # 3. Генерация system prompt (для логов)
    system_prompt = (
        "Ты — помощник QA-инженера. Проанализируй логи и предоставь структурированный отчёт. "
        "Структура ответа JSON: {\"summary\": str, \"issues\": [{\"type\": \"ERROR\"|\"WARN\"|\"INFO\", "
        "\"message\": str, \"recommendation\": str}]}. "
        "Игнорируй маскированные поля (вместо [MASKED])."
    )

    # 4. Формирование тела запроса (по аналогии с leopold_assessment_client.py)
    payload = {
        "uuid": "00000000-0000-0000-0000-000000000000",
        "chat": {
            "model": "Qwen/Qwen2.5-72B-Instruct",
            "contents": [
                {
                    "type": "text",
                    "text": masked_prompt,
                    "isUrl": False,
                    "isAudioAsUrl": False,
                    "idFile": 0,
                    "fileName": "log.txt",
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
            "system_prompt": system_prompt,
            "max_new_tokens": 15000,
            "no_repeat_ngram_size": 15,
            "repetition_penalty": 1.1,
            "temperature": 0.3,
            "top_k": 40,
            "top_p": 0.9,
            "chat_history": [
                {
                    "role": "user",
                    "content": masked_prompt,
                    "contents": [
                        {
                            "type": "text",
                            "text": masked_prompt,
                            "isUrl": False,
                            "isAudioAsUrl": False,
                            "idFile": 0,
                            "fileName": "log.txt",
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
                    ]
                }
            ]
        }
    }

    # 5. Вызов API (по аналогии с leopold_assessment_client.py)
    try:
        token = get_leopold_token()
        api_url = get_leopold_api_url()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }

        # Сохраняем тело запроса в файл для отладки (без токена)
        try:
            os.makedirs('uploads/debug', exist_ok=True)
            request_debug_file = 'uploads/debug/leopold_api_logs_request.json'
            with open(request_debug_file, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            print(f"Тело запроса сохранено в: {request_debug_file}")
        except Exception as e:
            print(f"Не удалось сохранить тело запроса API: {e}")

        # Отправляем запрос с retry на 502/503/504
        max_attempts = 3
        response = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = requests.post(api_url, headers=headers, json=payload, timeout=(30, 2400))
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

        # Извлекаем текст ответа
        result_data = response.json()

        # Сохраняем полный ответ в файл для отладки
        try:
            debug_file = 'uploads/debug/leopold_api_logs_response.json'
            with open(debug_file, 'w', encoding='utf-8') as f:
                json.dump(result_data, f, ensure_ascii=False, indent=2)
            print(f"Полный ответ сохранён в: {debug_file}")
        except Exception as e:
            print(f"Не удалось сохранить ответ API: {e}")

        # 6. Обработка ответа (по аналогии с leopold_assessment_client.py)
        analysis = None
        message_text = ""

        try:
            # Обработка ответа от API (массив с message.content)
            # Пример: [{"uuid": "...", "message": {"content": "...", ...}}]
            if isinstance(result_data, list) and len(result_data) > 0:
                first_msg = result_data[0]
                if isinstance(first_msg, dict):
                    msg = first_msg.get("message", {})
                    if isinstance(msg, dict):
                        message_text = msg.get("content", "")
            
            # Если не нашли в массиве, пробуем стандартные ключи
            if not message_text and isinstance(result_data, dict):
                for key in ['response', 'text', 'content', 'message', 'analysis']:
                    if key in result_data:
                        val = result_data[key]
                        if isinstance(val, str):
                            message_text = val
                            break
                        elif isinstance(val, dict) and 'content' in val:
                            message_text = val.get('content', '')
                            break
                        elif isinstance(val, dict) and 'text' in val:
                            message_text = val.get('text', '')
                            break
                
                # Если нет текста в ключах, ищем в choices (как в OpenAI API)
                if not message_text and 'choices' in result_data:
                    choices = result_data.get('choices', [])
                    if choices and isinstance(choices, list) and len(choices) > 0:
                        first_choice = choices[0]
                        if isinstance(first_choice, dict):
                            message_text = first_choice.get('message', {}).get('content', '') or first_choice.get('text', '')
            
            # Если нет текста, пробуем найти любой строковый ключ
            if not message_text and isinstance(result_data, dict):
                for key, value in result_data.items():
                    if isinstance(value, str) and value.strip():
                        message_text = value
                        break
                    elif isinstance(value, dict):
                        for subkey in ['content', 'text', 'response']:
                            if subkey in value:
                                message_text = value[subkey]
                                break
                        if message_text:
                            break

            # Если нет текста, но есть структура, сохраняем её в analysis
            if not message_text and isinstance(result_data, dict):
                analysis = result_data
                message_text = "Анализ выполнен, но текст ответа пуст"

            if not message_text:
                return {
                    "success": False,
                    "message": "Не удалось извлечь текст из ответа API",
                    "analysis": None
                }

            # Попытка распарсить как JSON
            try:
                analysis = json.loads(message_text)
            except json.JSONDecodeError:
                # Если не JSON — сохраняем как plain text (для UI)
                analysis = {"summary": message_text, "issues": []}

        except Exception as e:
            return {
                "success": False,
                "message": f"Ошибка парсинга анализа: {str(e)}",
                "analysis": None
            }

        return {
            "success": True,
            "message": "Анализ завершён",
            "analysis": analysis
        }

    except requests.exceptions.HTTPError as e:
        status = getattr(e.response, "status_code", None) if e.response else None
        return {
            "success": False,
            "message": f"HTTP ошибка API: {status} {e.response.reason if e.response else ''}",
            "analysis": None
        }
    except requests.exceptions.ConnectionError as e:
        return {
            "success": False,
            "message": f"Ошибка соединения с API: {str(e)}",
            "analysis": None
        }
    except requests.exceptions.Timeout:
        return {
            "success": False,
            "message": "Таймаут соединения с API",
            "analysis": None
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Непредвиденная ошибка: {str(e)}",
            "analysis": None
        }
