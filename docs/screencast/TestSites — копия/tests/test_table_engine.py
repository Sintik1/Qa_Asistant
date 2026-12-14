"""Тесты table_engine: сценарные таблицы не должны давать table-driven кейсы."""
import sys

sys.path.insert(0, ".")

from core.table_engine import (
    build_table_driven_test_cases,
    is_scenario_layout_table,
    remove_ai_table_row_cases,
)


def test_scenario_table_skipped():
    meta = {
        "table_number": 1,
        "title": "Создание заявки на ТО",
        "headers": ["Действующие лица", "Оператор"],
        "data_rows": [["1", "Оператор нажал кнопку"]],
    }
    assert is_scenario_layout_table(meta) is True
    assert build_table_driven_test_cases([meta]) == []


def test_rules_table_kept():
    meta = {
        "table_number": 4,
        "title": "из CRM в АСРЗ",
        "section_title": "Правила маршрутизации Заявок на ТО",
        "headers": ["Условие", "Маршрут", "Авто (А) / Ручн (Р)"],
        "data_rows": [["услуга Ключ", "ДЭФИР/2 ЛТП", "А"]],
    }
    assert is_scenario_layout_table(meta) is False
    cases = build_table_driven_test_cases([meta])
    assert len(cases) == 1
    assert "соответствие строки таблицы" in cases[0]["Step"].lower()
    assert len(cases[0]["Name"]) <= 100
    assert cases[0]["Name"].startswith("Таблица 4 из раздела Правила маршрутизации")


def test_long_table_title_shortened():
    meta = {
        "table_number": 2,
        "title": (
            "1) новое поле маршрут (route) и занятое окно в графике - изменить "
            "действующий маршрут прохождения Клиентского ТТ в АСРЗ"
        ),
        "section_title": "Правила маршрутизации",
        "headers": ["условие", "маршрут"],
        "data_rows": [["тест", "3ЛТП"]],
    }
    cases = build_table_driven_test_cases([meta])
    assert len(cases) == 1
    assert len(cases[0]["Name"]) <= 100
    assert "маршрут" in cases[0]["Name"].lower()


def test_ai_table_case_removed_when_table_driven_exists():
    ai_cases = [
        {
            "Name": "Таблица 1",
            "Status": "Approved",
            "Step": "Проверить, что значения таблицы отображаются",
            "Expected Result": "OK",
        },
        {
            "Name": "Основные требования",
            "Status": "Approved",
            "Step": "Проверить, что акция доступна",
            "Expected Result": "OK",
        },
    ]
    out = remove_ai_table_row_cases(ai_cases, [{"table_number": 1, "first_col_values": ["A"]}])
    assert len(out) == 1
    assert out[0]["Name"] == "Основные требования"


def test_ai_table_technical_name_removed_when_table_driven_exists():
    ai_cases = [
        {
            "Name": "TABLE_5",
            "Status": "Approved",
            "Step": "Проверить параметры строки таблицы",
            "Expected Result": "OK",
        },
        {
            "Name": "Основные требования",
            "Status": "Approved",
            "Step": "Проверить, что акция доступна",
            "Expected Result": "OK",
        },
    ]
    out = remove_ai_table_row_cases(ai_cases, [{"table_number": 5, "first_col_values": []}])
    assert len(out) == 1
    assert out[0]["Name"] == "Основные требования"


def test_ai_table_field_rows_removed_when_table_driven_exists():
    ai_cases = [
        {"Name": "#1: Wi-Fi роутер", "Status": "Approved", "Step": "", "Expected Result": ""},
        {"Name": "ID: 1119", "Status": "Approved", "Step": "ТП настроен", "Expected Result": "OK"},
        {"Name": "Group=EXXX", "Status": "Approved", "Step": "Проверить код продукта", "Expected Result": "OK"},
        {"Name": "Входвыход=Нарушение конфигурации", "Status": "Approved", "Step": "Проверить сообщение", "Expected Result": "OK"},
        {
            "Name": "Основные требования",
            "Status": "Approved",
            "Step": "Проверить, что акция доступна",
            "Expected Result": "OK",
        },
    ]
    out = remove_ai_table_row_cases(ai_cases, [{"table_number": 5, "first_col_values": []}])
    assert len(out) == 1
    assert out[0]["Name"] == "Основные требования"


if __name__ == "__main__":
    test_scenario_table_skipped()
    test_rules_table_kept()
    test_long_table_title_shortened()
    print("OK")
