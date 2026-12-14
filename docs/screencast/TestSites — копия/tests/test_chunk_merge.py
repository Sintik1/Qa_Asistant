"""Тесты склейки тест-кейсов из чанков."""
import sys

sys.path.insert(0, ".")

from core.chunk_merge import (
    apply_section_prefix,
    dedupe_test_cases,
    filter_incomplete_test_cases,
    group_test_cases_by_name,
    merge_chunk_test_cases,
)


def test_dedupe_keeps_longer_step():
    # Одинаковый ключ после normalize(name|step|expected), разная «сырая» длина Step
    cases = [
        {"Name": "A", "Status": "Approved", "Step": "Короткий", "Expected Result": "OK"},
        {"Name": "A", "Status": "Approved", "Step": "Короткий   ", "Expected Result": "OK"},
    ]
    out = dedupe_test_cases(cases)
    assert len(out) == 1
    assert len(out[0]["Step"]) >= len("Короткий   ")


def test_no_section_prefix_added():
    cases = [{"Name": "Проверка входа", "Status": "Approved", "Step": "S", "Expected Result": "E"}]
    out = apply_section_prefix(cases, "CRM")
    assert out[0]["Name"] == "Проверка входа"
    assert not out[0]["Name"].startswith("[")


def test_strips_section_prefix_and_shortens_long_name():
    long_name = (
        "[Раздел 1] Реализовать возможность добавления комментария в открытую "
        "Заявку на ТО и передачу ее в АСРЗ, а также получение всех комментариев из АСРЗ"
    )
    cases = [{"Name": long_name, "Status": "Approved", "Step": "S", "Expected Result": "E"}]
    out = apply_section_prefix(cases, "Раздел 1")
    assert not out[0]["Name"].startswith("[")
    assert "Раздел 1" not in out[0]["Name"]
    assert len(out[0]["Name"]) <= 100


def test_strips_prefix_keeps_meaningful_title():
    cases = [
        {
            "Name": "[Раздел 1] BIS. Настроить ТПз рассрочки и единовременной продажи",
            "Status": "Approved",
            "Step": "S",
            "Expected Result": "E",
        }
    ]
    out = apply_section_prefix(cases, "Раздел 1")
    assert out[0]["Name"] == "BIS. Настроить ТПз рассрочки и единовременной продажи"


def test_merge_chunk_results():
    table = [{"Name": "Таблица 1", "Status": "Approved", "Step": "T", "Expected Result": "E"}]
    chunks = [
        {"title": "Раздел 1", "cases": [{"Name": "Кейс A", "Status": "Approved", "Step": "S", "Expected Result": "E"}], "ok": True, "warning": ""},
        {"title": "Раздел 2", "cases": [], "ok": False, "warning": "timeout"},
    ]
    merged, warnings = merge_chunk_test_cases(table, chunks)
    assert len(merged) == 2
    assert merged[0]["Name"] == "Таблица 1"
    assert merged[1]["Name"] == "Кейс A"
    assert not merged[1]["Name"].startswith("[")
    assert warnings


def test_requirement_aware_dedupe_keeps_different_intents():
    cases = [
        {
            "Name": "Статус заявки",
            "Status": "Approved",
            "Step": "[REQ: 1.2] Проверить отображение статуса заявки",
            "Expected Result": "Статус отображается",
        },
        {
            "Name": "Проверка статуса заявки",
            "Status": "Approved",
            "Step": "[REQ: 1.2] Проверить корректное отображение статуса заявки",
            "Expected Result": "Статус отображается",
        },
        {
            "Name": "Негативная проверка статуса заявки",
            "Status": "Approved",
            "Step": "[REQ: 1.2] Проверить ошибку при некорректном статусе заявки",
            "Expected Result": "Показана ошибка",
        },
    ]
    out, stats = dedupe_test_cases(cases, return_stats=True)
    assert len(out) == 2
    assert stats["requirement_removed"] == 1


def test_dedupe_preserves_table_row_cases_with_same_name():
    cases = [
        {
            "Name": "Таблица 5 из раздела Калькулятор",
            "Status": "Approved",
            "Step": "Проверить соответствие строки таблицы: Group=EXXX; Код продукта=A",
            "Expected Result": "OK",
            "requirement_ids": ["TABLE_5_ROW_1"],
        },
        {
            "Name": "Таблица 5 из раздела Калькулятор",
            "Status": "Approved",
            "Step": "Проверить соответствие строки таблицы: Group=OPT; Код продукта=B",
            "Expected Result": "OK",
            "requirement_ids": ["TABLE_5_ROW_2"],
        },
    ]
    out, stats = dedupe_test_cases(cases, return_stats=True)
    assert len(out) == 2
    assert stats["requirement_removed"] == 0


def test_ai_id_names_replaced_by_section_title():
    cases = [
        {"Name": "S27.1", "Status": "Approved", "Step": "S", "Expected Result": "E"},
        {"Name": "24", "Status": "Approved", "Step": "S", "Expected Result": "E"},
        {"Name": "TABLE_9", "Status": "Approved", "Step": "S", "Expected Result": "E"},
    ]
    out = apply_section_prefix(cases, "3.3.1 Основные требования")
    assert out[0]["Name"] == "3.3.1 Основные требования"
    assert out[1]["Name"] == "3.3.1 Основные требования"
    assert out[2]["Name"] == "Таблица 9 из раздела 3.3.1 Основные требования"


def test_group_test_cases_by_name_merges_steps_and_expected_results():
    cases = [
        {
            "Name": "Таблица 9 из раздела 3.3.1 Основные требования",
            "Status": "Approved",
            "Step": "Проверить строку 1",
            "Expected Result": "Строка 1 корректна",
            "requirement_ids": ["TABLE_9_ROW_1"],
        },
        {
            "Name": "Другой кейс",
            "Status": "Approved",
            "Step": "Отдельный шаг",
            "Expected Result": "Отдельный результат",
        },
        {
            "Name": "Таблица 9 из раздела 3.3.1 Основные требования",
            "Status": "Approved",
            "Step": "Проверить строку 2",
            "Expected Result": "Строка 2 корректна",
            "requirement_ids": ["TABLE_9_ROW_2"],
        },
    ]

    out, stats = group_test_cases_by_name(cases, return_stats=True)

    assert len(out) == 2
    assert stats["merged_cases"] == 1
    assert out[0]["Step"] == "Проверить строку 1\nПроверить строку 2"
    assert out[0]["Expected Result"] == "Строка 1 корректна\nСтрока 2 корректна"
    assert out[0]["requirement_ids"] == ["TABLE_9_ROW_1", "TABLE_9_ROW_2"]
    assert out[1]["Name"] == "Другой кейс"


def test_filter_incomplete_test_cases_removes_empty_step_or_expected():
    cases = [
        {"Name": "#1: Wi-Fi роутер", "Status": "Approved", "Step": "", "Expected Result": ""},
        {"Name": "Без результата", "Status": "Approved", "Step": "Проверить действие", "Expected Result": ""},
        {"Name": "Без шага", "Status": "Approved", "Step": "", "Expected Result": "OK"},
        {"Name": "Полный кейс", "Status": "Approved", "Step": "Проверить действие", "Expected Result": "OK"},
    ]

    out, stats = filter_incomplete_test_cases(cases, return_stats=True)

    assert len(out) == 1
    assert out[0]["Name"] == "Полный кейс"
    assert stats["incomplete_removed"] == 3


if __name__ == "__main__":
    test_dedupe_keeps_longer_step()
    test_no_section_prefix_added()
    test_strips_section_prefix_and_shortens_long_name()
    test_strips_prefix_keeps_meaningful_title()
    test_merge_chunk_results()
    print("OK")
