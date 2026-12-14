"""Prompt Logger — сохранение промтов для анализа логов и ошибок.

Используется для диагностики и аудита вызовов API ИИ агента.
Безопасность: не логирует токены, маскирует чувствительные данные.
Минималистичный: стандартная библиотека Python (json, os, uuid, datetime).
"""
from __future__ import annotations
import json
import os
import uuid
from datetime import datetime
from typing import Dict, Any


def _mask_prompt(prompt: str) -> str:
    """
    Маскирует потенциально чувствительные данные в промпте.

    - Пароли, токены, ключи (по ключевым словам)
    - IP-адреса (опционально)
    - UUID/HEX (осторожно, может быть частью лога)
    - Email-адреса (опционально)

    :param prompt: исходный текст промпта
    :return: маскированный текст
    """
    if not isinstance(prompt, str) or not prompt.strip():
        return ""

    import re

    # Паттерны для чувствительных слов
    sensitive_patterns = [
        r'(?i)(password|pass|token|api_key|apikey|secret_key|secret|private_key)\s*[=:]\s*[^\s"\'\n]+',
        r'(?i)(bearer|basic)\s+[\w\-\.]+',
        r'[0-9a-f]{8,}\b',  # UUID/HEX
        r'(?<![\w\-])\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![\w\-])',  # IP-адреса
    ]

    masked = prompt
    for pattern in sensitive_patterns:
        masked = re.sub(pattern, '[MASKED]', masked, flags=re.MULTILINE)

    # Альтернатива: простая замена по ключевым словам
    keywords = [
        "password=", "password:", "pass=", "pass:", "token=", "token:",
        "api_key=", "api_key:", "secret=", "secret:", "secret_key=", "secret_key:",
        "private_key="
    ]
    for kw in keywords:
        masked = masked.replace(kw, kw[:-1] + "[MASKED]")

    return masked


def save_prompt_for_analysis(
    prompt: str,
    *,
    prompt_type: str = "user",
    api_request_id: str | None = None,
    debug_dir: str = "uploads/debug"
) -> Dict[str, Any]:
    """
    Сохраняет промпт в файл для последующего анализа логов и ошибок.

    :param prompt: текст промпта (пользовательский или системный)
    :param prompt_type: тип промпта ('user', 'system', 'response', 'error')
    :param api_request_id: UUID запроса (если есть, используется как часть имени файла)
    :param debug_dir: директория для сохранения отладочных файлов
    :return: метаданные о сохранённом файле
    """
    # 1. Валидация входных данных
    if not isinstance(prompt, str):
        raise TypeError("prompt должен быть строкой")
    if not prompt_type.strip():
        raise ValueError("prompt_type не может быть пустым")

    # 2. Генерация ID и пути
    request_id = api_request_id or str(uuid.uuid4())
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    filename = f"prompt_{prompt_type}_{request_id[:8]}_{timestamp}.json"
    filepath = os.path.join(debug_dir, filename)

    # 3. Маскирование чувствительных данных
    masked_prompt = _mask_prompt(prompt)

    # 4. Подготовка метаданных
    metadata = {
        "request_id": request_id,
        "timestamp": timestamp,
        "prompt_type": prompt_type.strip(),
        "original_length": len(prompt),
        "masked_length": len(masked_prompt),
        "is_masked": len(prompt) != len(masked_prompt),
        "content": masked_prompt
    }

    # 5. Создание директории и сохранение файла
    try:
        os.makedirs(debug_dir, exist_ok=True)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
    except Exception as e:
        raise IOError(f"Не удалось сохранить промпт: {e}")

    # 6. Возврат метаданных
    return {
        "success": True,
        "filepath": filepath,
        "request_id": request_id,
        "timestamp": timestamp,
        "prompt_type": prompt_type,
        "masked": metadata["is_masked"]
    }


def save_api_call_for_analysis(
    user_prompt: str,
    system_prompt: str,
    api_response: Any,
    *,
    request_id: str | None = None,
    debug_dir: str = "uploads/debug"
) -> Dict[str, Any]:
    """
    Сохраняет полный контекст API вызова: user prompt, system prompt, ответ API.

    :param user_prompt: текст пользовательского запроса
    :param system_prompt: системный промпт
    :param api_response: ответ API (строка, dict, list)
    :param request_id: UUID запроса
    :param debug_dir: директория для сохранения отладочных файлов
    :return: метаданные о сохранённых файлах
    """
    if not isinstance(api_response, (str, dict, list)):
        raise TypeError("api_response должен быть str, dict или list")

    # 1. Сохранение user prompt
    user_result = save_prompt_for_analysis(
        user_prompt,
        prompt_type="user",
        api_request_id=request_id,
        debug_dir=debug_dir
    )

    # 2. Сохранение system prompt
    system_result = save_prompt_for_analysis(
        system_prompt,
        prompt_type="system",
        api_request_id=request_id,
        debug_dir=debug_dir
    )

    # 3. Сохранение ответа API
    request_id = user_result["request_id"]
    timestamp = user_result["timestamp"]

    # Преобразуем ответ API в строку для логирования
    if isinstance(api_response, (dict, list)):
        response_text = json.dumps(api_response, ensure_ascii=False, indent=2)
    else:
        response_text = str(api_response)

    response_filepath = os.path.join(
        debug_dir,
        f"prompt_response_{request_id[:8]}_{timestamp}.json"
    )

    # Маскируем ответ (вдруг там попали чувствительные данные)
    masked_response = _mask_prompt(response_text)

    response_metadata = {
        "request_id": request_id,
        "timestamp": timestamp,
        "original_length": len(response_text),
        "masked_length": len(masked_response),
        "is_masked": len(response_text) != len(masked_response),
        "content": masked_response
    }

    try:
        with open(response_filepath, 'w', encoding='utf-8') as f:
            json.dump(response_metadata, f, ensure_ascii=False, indent=2)
    except Exception as e:
        raise IOError(f"Не удалось сохранить ответ API: {e}")

    return {
        "success": True,
        "request_id": request_id,
        "files": {
            "user_prompt": user_result["filepath"],
            "system_prompt": system_result["filepath"],
            "api_response": response_filepath
        },
        "timestamps": {
            "user": user_result["timestamp"],
            "system": system_result["timestamp"],
            "response": timestamp
        }
    }