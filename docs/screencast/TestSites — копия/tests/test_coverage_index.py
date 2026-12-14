"""Тесты индекса требований для coverage audit."""
import sys

sys.path.insert(0, ".")

from core.coverage_index import (
    build_requirement_index,
    format_requirements_block,
    requirements_for_text,
)


def test_build_requirement_index_from_numbered_prose():
    prose = (
        "3. Основные требования\n\n"
        "1. Пользователь должен видеть статус заявки. "
        "2. Система должна передавать маршрут в АСРЗ."
    )
    index = build_requirement_index(prose)
    ids = [r["id"] for r in index]
    assert "1" in ids
    assert "2" in ids
    assert all(r["section"] == "3. Основные требования" for r in index)


def test_build_requirement_index_from_tables_meta():
    index = build_requirement_index(
        "",
        tables_meta=[
            {
                "table_number": 4,
                "title": "Маршруты",
                "headers": ["Условие", "Маршрут"],
                "data_rows": [["услуга Ключ", "3ЛТП"]],
            }
        ],
    )
    assert index[0]["id"] == "TABLE_4_ROW_1"
    assert "Условие=услуга Ключ" in index[0]["text"]


def test_requirements_for_text_and_prompt_block():
    prose = "1. Пользователь должен видеть статус заявки. 2. Система должна передавать маршрут."
    index = build_requirement_index(prose)
    selected = requirements_for_text(index, "Пользователь должен видеть статус заявки")
    block = format_requirements_block(selected)
    assert selected
    assert "REQUIREMENTS_IN_THIS_FRAGMENT" in block
    assert selected[0]["id"] in block


def test_plain_numbers_and_dates_are_not_requirement_ids():
    prose = (
        "Основные требования\n\n"
        "Реализовать продажу в рассрочку на 24 месяца. "
        "Период проведения акции до 31.12.2023 включительно. "
        "Максимальное количество замен = 1000."
    )
    index = build_requirement_index(prose)
    ids = [r["id"] for r in index]
    assert "24" not in ids
    assert "31.12.2023" not in ids
    assert "1000" not in ids
    assert ids == ["S2.1"]


def test_build_requirement_index_includes_bullets_and_short_list_items():
    prose = (
        "Опция включает в себя следующие работы:\n\n"
        "• согласование с клиентом места и способа монтажа Оборудования;\n\n"
        "• проверка уровня сигнала Wi-fi;\n\n"
        "Wi-Fi роутер\n\n"
        "Заказ нового об-я по акции недоступен."
    )
    index = build_requirement_index(prose)
    texts = " ".join(r["text"] for r in index).lower()
    assert "согласование с клиентом" in texts
    assert "проверка уровня сигнала" in texts
    assert "wi-fi роутер" in texts
    assert "заказ нового об-я по акции недоступен" in texts


def test_date_only_match_still_indexes_paragraph():
    prose = (
        "Период проведения Акции – с момента реализации по 31.12.2023. "
        "Прием заявок на подключение услуг на условиях Акции осуществляется "
        "с даты реализации по 31.12.2023 включительно."
    )
    index = build_requirement_index(prose)
    assert len(index) == 1
    assert "31.12.2023" in index[0]["text"]


def test_multiline_section_splits_into_separate_requirements():
    prose = (
        "В Акции участвует Оборудование:\n"
        "Wi-Fi роутер\n"
        "модем с опцией OPT1\n"
        "Повторное участие в Акции не допускается."
    )
    index = build_requirement_index(prose)
    texts = " ".join(r["text"] for r in index).lower()
    assert "wi-fi роутер" in texts
    assert "модем с опцией opt1" in texts
    assert "повторное участие" in texts
    assert len(index) >= 3
