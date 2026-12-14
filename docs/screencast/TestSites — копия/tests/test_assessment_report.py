"""Автотесты парсера предоценки и текстового отчёта.

Покрытие (см. FULL_REGRESSION.md: RA-26, AUTO-01):
- альтернативный JSON Leopold (analysis.*, testing_estimation);
- битый JSON с массивами в сыром тексте;
- оценка времени из markdown («Начальная оценка», «Итоговая оценка», «Запас 30%»);
- полнота разделов в generate_text_report().

Запуск:
    python tests/test_assessment_report.py
    python -m pytest tests/test_assessment_report.py -q
"""
import sys

sys.path.insert(0, ".")

from core.requirements_assessment import parse_assessment_response
from core.assessment_report import generate_text_report

USER_RESPONSE = r'''```json
{
  "language_detected": "ru",
  "analysis": {
    "unclear_formulations": [
      "Неясно, что именно подразумевается под 'Доп. параметры' в таблице BIS.",
      "Непонятно, как будет выглядеть фиксация в каналах продаж."
    ],
    "completeness_and_consistency": [
      "Требования к настройкам в BIS и CRM полностью описаны."
    ],
    "duplicates_and_gaps": [
      "В таблице BIS есть дубликат строки T1-дубль."
    ],
    "contradictions_and_errors": [
      "В таблице CRM, строка 5, указано противоречие."
    ],
    "functional_requirements": [
      "Настроить новую подписку.",
      "Добавить подписку в BIS и CRM."
    ],
    "non_functional_requirements": [
      "Подключенная подписка отображается стандартным образом."
    ],
    "testing_estimation": {"base_days": 5, "buffer_days": 2, "total_days": 7}
  }
}
```

### Комментарии:
2. **Неясные формулировки**:
   - В таблице BIS не указано Доп. параметры.
7. **Оценка времени тестирования**:
   - Основное время: 5 рабочих дней.
   - Итого: 7 рабочих дней.
'''

MARKDOWN_TIME_ALT_LABELS = r'''```json
{
  "language_detected": "ru",
  "analysis": {
    "unclear_formulations": ["Неясная формулировка в разделе 2."],
    "functional_requirements": ["Настроить подписку."]
  }
}
```

### Комментарии:
7. **Оценка времени тестирования**:
   - Начальная оценка: 15 рабочих дней.
   - Запас 30%: 4.5 рабочих дня.
   - Итоговая оценка: 19.5 рабочих дней.
'''

BROKEN_JSON_WITH_ARRAYS = r'''
"unclear_formulations": [
  "Пункт один",
  "Пункт два"
],
"functional_requirements": [
  "Функция A",
  "Функция B"
],
"testing_estimation": {
  "base_days": 5,
  "buffer_days": 2,
  "total_days": 7
}
'''


def test_full_response_has_all_sections_in_report():
    analysis = parse_assessment_response(USER_RESPONSE)
    text = generate_text_report(analysis).decode("utf-8")

    assert len(analysis["issues"]["unclear"]) >= 2
    assert len(analysis["issues"]["incomplete"]) >= 1
    assert len(analysis["classification"]["functional"]) >= 2
    assert analysis["time_estimate"]["total_with_buffer_days"] == 7.0

    assert "Неясные формулировки:" in text
    assert "Полнота и согласованность:" in text
    assert "Дубли и пропуски:" in text
    assert "Противоречия и ошибки:" in text
    assert "Функциональные требования:" in text
    assert "Нефункциональные требования:" in text
    assert "Доп. параметры" in text


def test_alternative_time_labels_from_markdown():
    analysis = parse_assessment_response(MARKDOWN_TIME_ALT_LABELS)
    time_est = analysis["time_estimate"]

    assert time_est.get("is_fallback") is not True
    assert time_est["base_days"] == 15.0
    assert time_est["buffer_days"] == 4.5
    assert time_est["total_with_buffer_days"] == 19.5

    text = generate_text_report(analysis).decode("utf-8")
    assert "15" in text
    assert "19.5" in text
    assert "Оценка по умолчанию" not in text


def test_broken_json_still_extracts_sections():
    analysis = parse_assessment_response(BROKEN_JSON_WITH_ARRAYS)
    assert len(analysis["issues"]["unclear"]) == 2
    assert len(analysis["classification"]["functional"]) == 2
    assert analysis["time_estimate"]["total_with_buffer_days"] == 7.0


if __name__ == "__main__":
    test_full_response_has_all_sections_in_report()
    test_alternative_time_labels_from_markdown()
    test_broken_json_still_extracts_sections()
    print("OK")
