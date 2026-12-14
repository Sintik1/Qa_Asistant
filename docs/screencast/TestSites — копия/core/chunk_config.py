"""Пороги и лимиты чанкинга больших документов."""
import os


def _int_env(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def chunking_enabled():
  """Отключение чанкинга: CHUNKING_ENABLED=0 (откат к одному запросу)."""
  return os.getenv("CHUNKING_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")


SINGLE_MAX = _int_env("CHUNK_SINGLE_MAX", 12000)
CHUNKED_MAX = _int_env("CHUNK_CHUNKED_MAX", 120000)
HARD_MAX = _int_env("CHUNK_HARD_MAX", 500000)
CHUNK_TARGET_CHARS = _int_env("CHUNK_TARGET_CHARS", 10000)
CHUNK_MIN_CHARS = _int_env("CHUNK_MIN_CHARS", 1500)
CHUNK_MAX_COUNT_CAP = _int_env("CHUNK_MAX_COUNT_CAP", 40)
CHUNK_SECTION_SOFT_MAX = _int_env("CHUNK_SECTION_SOFT_MAX", 25000)


def _bool_env(name, default=True):
    raw = os.getenv(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in ("0", "false", "no", "off")


def chunk_strict_system_prompt_enabled():
    """
    Отдельный system_prompt для чанков (без best-effort галлюцинаций).
    Откат без изменения кода: CHUNK_STRICT_SYSTEM_PROMPT=0
    """
    return _bool_env("CHUNK_STRICT_SYSTEM_PROMPT", True)


def chunk_request_temperature():
    """Temperature для запросов Leopold в режиме чанков (при strict system prompt)."""
    try:
        return float(os.getenv("CHUNK_TEMPERATURE", "0"))
    except (TypeError, ValueError):
        return 0.0


def section_first_chunking_enabled():
    """Section-first чанкинг: не смешивать разделы и не резать их без необходимости."""
    return _bool_env("SECTION_FIRST_CHUNKING", True)


def chunk_requirement_grounding_enabled():
    """Добавлять в chunk prompt индекс требований фрагмента."""
    return _bool_env("CHUNK_REQUIREMENT_GROUNDING", True)


def coverage_audit_enabled():
    """Строить локальный отчёт покрытия после генерации."""
    return _bool_env("COVERAGE_AUDIT", True)


def coverage_filter_unanchored_enabled():
    """Удалять кейсы без опоры в ТЗ. По умолчанию только отчёт, без фильтрации."""
    return _bool_env("COVERAGE_FILTER_UNANCHORED", False)
