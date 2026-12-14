"""Регрессии парсинга Expected Result."""
import sys

sys.path.insert(0, ".")

from core.parse_engine import parse_ai_response_to_test_cases


def test_empty_expected_result_gets_default(tmp_path):
    raw = "Name,Status,Step,Expected Result\nA,Approved,Проверить что-то,\n"
    cases = parse_ai_response_to_test_cases(raw, upload_folder=str(tmp_path))
    assert cases[0]["Expected Result"] == "Соответствует требованиям документа."
