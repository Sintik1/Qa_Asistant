"""Тесты имён скачиваемых файлов."""
import sys

sys.path.insert(0, ".")

from core.download_names import (
    build_assessment_download_filename,
    build_test_cases_download_filename,
    resolve_task_name,
    sanitize_task_name,
)


def test_build_test_cases_filename():
    assert build_test_cases_download_filename("CRM-1234 Маршрутизация") == (
        "Тест кейсы.CRM-1234 Маршрутизация.csv"
    )


def test_build_assessment_filename():
    assert build_assessment_download_filename("Заявка на ТО", "docx") == (
        "Предоценка и анализ требований.Заявка на ТО.docx"
    )


def test_resolve_from_filename():
    assert resolve_task_name(source_filename="ТЗ_график_v2.docx") == "ТЗ_график_v2"


def test_sanitize_invalid_chars():
    assert sanitize_task_name('Задача: "А/Б"') == "Задача А Б"


def test_empty_task_name_fallback():
    assert resolve_task_name() == "Без названия"


if __name__ == "__main__":
    test_build_test_cases_filename()
    test_build_assessment_filename()
    test_resolve_from_filename()
    test_sanitize_invalid_chars()
    test_empty_task_name_fallback()
    print("OK")
