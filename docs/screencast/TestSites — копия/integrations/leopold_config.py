"""Общие настройки подключения к Leopold API.

Токен и URL читаются из `.env` в корне проекта (путь вычисляется от этого файла,
не зависит от текущей рабочей директории). Для Docker — из переменных окружения,
если `.env` в контейнере отсутствует.
"""

from __future__ import annotations

import os

_CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_CONFIG_DIR)
_ENV_PATH = os.path.join(_PROJECT_ROOT, ".env")

_DEFAULT_API_URL = "https://ai/api/chat"
_LEOPOLD_KEYS = ("LEOPOLD_TOKEN", "LEOPOLD_API_URL")

_FILE_CACHE: dict = {"mtime": None, "values": {}, "encoding": None}


def _strip_env_value(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1].strip()
    return value


def _decode_env_bytes(raw: bytes) -> tuple[str, str]:
    if raw.startswith(b"\xff\xfe"):
        return raw.decode("utf-16-le"), "utf-16-le"
    if raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16-be"), "utf-16-be"
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    # UTF-16 без BOM (Блокнот Windows «Юникод» обычно с BOM, но встречается и так)
    if b"\x00" in raw[: min(len(raw), 200)]:
        for enc in ("utf-16-le", "utf-16-be"):
            try:
                text = raw.decode(enc)
                if "LEOPOLD" in text or "=" in text:
                    return text, f"{enc}-no-bom"
            except UnicodeDecodeError:
                continue
    for encoding in ("utf-8", "cp1251", "latin-1"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def _parse_env_text(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.lower().startswith("export "):
            stripped = stripped[7:].strip()
        if "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        if not key:
            continue
        result[key] = _strip_env_value(value)
    return result


def _read_env_file(path: str) -> tuple[dict[str, str], str | None]:
    if not os.path.isfile(path):
        return {}, None
    with open(path, "rb") as f:
        raw = f.read()
    if not raw:
        return {}, "empty"
    text, encoding = _decode_env_bytes(raw)
    return _parse_env_text(text), encoding


def _reload_env_file_cache() -> dict[str, str]:
    global _FILE_CACHE
    if not os.path.isfile(_ENV_PATH):
        _FILE_CACHE = {"mtime": None, "values": {}, "encoding": None}
        return {}
    mtime = os.path.getmtime(_ENV_PATH)
    if _FILE_CACHE.get("mtime") == mtime:
        return _FILE_CACHE.get("values") or {}
    values, encoding = _read_env_file(_ENV_PATH)
    _FILE_CACHE = {"mtime": mtime, "values": values, "encoding": encoding}
    return values


def _load_project_env() -> None:
    """dotenv + явная подстановка LEOPOLD_* из файла в os.environ."""
    file_values = _reload_env_file_cache()
    try:
        from dotenv import load_dotenv
        if os.path.isfile(_ENV_PATH):
            load_dotenv(_ENV_PATH, override=True, encoding="utf-8")
    except ImportError:
        pass
    except Exception:
        # Некорректная UTF-8 для dotenv — полагаемся на ручной парсер
        pass
    for key in _LEOPOLD_KEYS:
        if key in file_values and file_values[key]:
            os.environ[key] = file_values[key]


_load_project_env()


def _get_from_file(key: str) -> str:
    values = _reload_env_file_cache()
    if key in values and values[key]:
        return values[key]
    return ""


def get_leopold_api_url() -> str:
    _load_project_env()
    url = _get_from_file("LEOPOLD_API_URL") or os.getenv("LEOPOLD_API_URL", "")
    url = url.strip()
    return url or _DEFAULT_API_URL


LEOPOLD_API_URL = get_leopold_api_url()


def get_leopold_token() -> str:
    _load_project_env()
    token = _get_from_file("LEOPOLD_TOKEN") or os.getenv("LEOPOLD_TOKEN", "")
    return token.strip()


LEOPOLD_TOKEN = get_leopold_token()


def leopold_config_status() -> dict:
    """Диагностика без утечки секрета."""
    _load_project_env()
    file_values = _reload_env_file_cache()
    token = get_leopold_token()
    file_token = (file_values.get("LEOPOLD_TOKEN") or "").strip()
    env_token = (os.getenv("LEOPOLD_TOKEN") or "").strip()
    file_url = (file_values.get("LEOPOLD_API_URL") or "").strip()
    return {
        "env_file": _ENV_PATH,
        "env_file_exists": os.path.isfile(_ENV_PATH),
        "env_file_encoding": _FILE_CACHE.get("encoding"),
        "api_url": get_leopold_api_url(),
        "api_url_in_file": bool(file_url),
        "token_configured": bool(token),
        "token_length": len(token),
        "token_in_file": bool(file_token),
        "token_in_file_length": len(file_token),
        "token_in_process_env": bool(env_token),
        "token_in_process_env_length": len(env_token),
        "config_source": (
            "file" if file_token else ("process_env" if env_token else "missing")
        ),
    }


def require_leopold_token() -> str:
    token = get_leopold_token()
    if token:
        return token

    status = leopold_config_status()
    hint = (
        f"Файл конфигурации: {status['env_file']} "
        f"(существует: {status['env_file_exists']}). "
        "Убедитесь, что строка LEOPOLD_TOKEN=... заполнена, файл сохранён в UTF-8 "
        "(не UTF-16 через Блокнот Windows) и приложение перезапущено. "
        "Диагностика: python tools/check_leopold_env.py"
    )
    if status["env_file_exists"] and not status["token_in_file"]:
        hint += " В .env ключ LEOPOLD_TOKEN найден, но значение пустое или не прочитано."
    raise ValueError(f"LEOPOLD_TOKEN не установлен. {hint}")
