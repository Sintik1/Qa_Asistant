"""Тесты rule-based coverage matcher."""
import sys

sys.path.insert(0, ".")

from core.coverage_matcher import (
    annotate_cases_with_requirement_ids,
    build_coverage_report,
    extract_requirement_ids_from_case,
)


def test_extract_requirement_ids_from_req_tag():
    case = {"Name": "A", "Step": "[REQ: 3.4.2] Проверить статус", "Expected Result": "OK"}
    assert extract_requirement_ids_from_case(case) == ["3.4.2"]


def test_annotate_cases_by_explicit_id():
    index = [{"id": "3.4.2", "text": "Пользователь видит статус", "source": "prose"}]
    cases = [{"Name": "A", "Step": "[REQ: 3.4.2] Проверить статус", "Expected Result": "OK"}]
    annotated = annotate_cases_with_requirement_ids(cases, index)
    assert annotated[0]["requirement_ids"] == ["3.4.2"]


def test_coverage_report_counts_uncovered_and_unanchored():
    index = [
        {"id": "1", "text": "Пользователь видит статус заявки", "source": "prose"},
        {"id": "2", "text": "Система передает маршрут", "source": "prose"},
    ]
    cases = [
        {"Name": "Статус", "Step": "[REQ: 1] Проверить статус заявки", "Expected Result": "OK"},
        {"Name": "Лишний", "Step": "Проверить авторизацию", "Expected Result": "OK"},
    ]
    report = build_coverage_report(index, cases)
    assert report["coverage_pct"] == 50.0
    assert report["uncovered"] == ["2"]
    assert report["unanchored_count"] == 1
