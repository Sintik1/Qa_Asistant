"""Тесты восстановления CSV-строк и нормализации кавычек."""
import csv
import io
import sys

sys.path.insert(0, ".")

from core.csv_row_repair import normalize_csv_field_value, repair_csv_row
from core.csv_writer import generate_csv


def test_normalize_csv_field_value_unescapes_leopold_quotes():
    raw = r'Чек-бокс \Поставить в график\" доступен.'
    out = normalize_csv_field_value(raw)
    assert '\\"' not in out
    assert "Поставить в график" in out
    assert '.""' not in out


def test_repair_step_merged_expected_wink_case():
    cells = [
        "[Обращения] Запрет создания Заявки на ТО",
        "Approved",
        (
            'Проверить, что кнопка \\Создать заявку на ТО\\" заблокирована для всех видов '
            'оборудования, кроме оборудования для услуги Wink ТВ Онлайн."", '
            'Кнопка \\Создать заявку на ТО\\" заблокирована для всех видов оборудования'
        ),
        "кроме Wink ТВ Онлайн.",
    ]
    fixed = repair_csv_row(cells)
    assert len(fixed) >= 4
    assert '.""' not in fixed[2]
    assert '."",' not in fixed[2]
    assert fixed[2].rstrip().endswith("Wink ТВ Онлайн.")
    assert fixed[3].startswith("Кнопка")
    assert "заблокирована" in fixed[3]


def test_generate_csv_no_broken_quote_patterns():
    cases = [
        {
            "Name": "Wink",
            "Status": "Approved",
            "Step": (
                'Проверить, что кнопка \\Создать заявку на ТО\\" заблокирована, '
                "кроме Wink ТВ Онлайн."
            ),
            "Expected Result": 'Кнопка \\Создать заявку на ТО\\" заблокирована.',
        }
    ]
    text = generate_csv(cases).decode("utf-8-sig")
    assert '.""' not in text
    assert '\\"' not in text
    rows = list(csv.reader(io.StringIO(text), delimiter=";", quotechar='"'))
    assert len(rows[1]) == 4
    assert "Поставить" in rows[1][2] or "Создать" in rows[1][2]


if __name__ == "__main__":
    test_normalize_csv_field_value_unescapes_leopold_quotes()
    test_repair_step_merged_expected_wink_case()
    test_generate_csv_no_broken_quote_patterns()
    print("OK")
