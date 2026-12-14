"""Имена файлов для выгрузки отчётов и тест-кейсов."""
import os
import re

_INVALID_FS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_TASK_NAME_MAX_LEN = 120

TEST_CASES_PREFIX = "Тест кейсы"
ASSESSMENT_PREFIX = "Предоценка и анализ требований"
DEFAULT_TASK_NAME = "Без названия"


def sanitize_task_name(name, max_len=_TASK_NAME_MAX_LEN):
    text = str(name or "").strip()
    text = _INVALID_FS_CHARS.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip(".")
    if not text:
        return DEFAULT_TASK_NAME
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text or DEFAULT_TASK_NAME


def task_name_from_filename(filename):
    base = os.path.basename(str(filename or "").strip())
    if not base:
        return ""
    return os.path.splitext(base)[0].strip()


def resolve_task_name(explicit_name="", source_filename=""):
    explicit = str(explicit_name or "").strip()
    if explicit:
        return sanitize_task_name(explicit)
    from_file = task_name_from_filename(source_filename)
    if from_file:
        return sanitize_task_name(from_file)
    return DEFAULT_TASK_NAME


def build_test_cases_download_filename(task_name):
    task = sanitize_task_name(task_name)
    return f"{TEST_CASES_PREFIX}.{task}.csv"


def build_assessment_download_filename(task_name, extension):
    task = sanitize_task_name(task_name)
    ext = str(extension or "txt").lstrip(".").lower() or "txt"
    return f"{ASSESSMENT_PREFIX}.{task}.{ext}"
