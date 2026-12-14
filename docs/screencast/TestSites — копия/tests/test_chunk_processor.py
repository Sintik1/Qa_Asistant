"""Тесты обработки чанков (mock Leopold)."""

import os
import sys
import tempfile

from unittest.mock import patch

sys.path.insert(0, ".")

from core import chunk_config
from core.chunk_planner import build_chunk_plan
from core.chunk_processor import generate_test_cases_chunked, _filter_invalid_chunk_cases


def _fake_engine(**kwargs):
    chunk = kwargs.get("chunk_context") or {}
    idx = chunk.get("index", 1)
    return {
        "full_prompt": f"prompt chunk {idx}",
        "quality": {"score": 80, "issues": [], "recommendations": []},
        "project_context": {},
        "selected_examples": [],
        "anti_patterns": [],
        "prompt_blocks": {},
    }


def test_generate_two_chunks():
    prose = "Раздел один.\n\n" + ("Текст требования. " * 20) + "\n\nРаздел два.\n\n" + ("Ещё текст. " * 20)
    with patch.object(chunk_config, "chunking_enabled", lambda: True), patch.object(
        chunk_config, "SINGLE_MAX", 50
    ), patch.object(
        chunk_config, "CHUNK_TARGET_CHARS", 40
    ), patch.object(chunk_config, "CHUNK_MIN_CHARS", 0):
        plan = build_chunk_plan(prose)
        assert plan.mode == "chunked"
        assert len(plan.chunks) >= 2

        calls = []

        def simulate(prompt, debug_file_path=None, debug_request_path=None, debug_response_path=None, chunk_mode=False):
            calls.append((prompt, debug_request_path, debug_response_path, chunk_mode))
            if debug_request_path:
                with open(debug_request_path, "w", encoding="utf-8") as f:
                    f.write('{"mock":"request"}')
            if debug_response_path:
                with open(debug_response_path, "w", encoding="utf-8") as f:
                    f.write('{"mock":"response"}')
            n = len(calls)
            return [{
                "Name": f"Кейс {n}",
                "Status": "Approved",
                "Step": f"Проверить шаг {n}",
                "Expected Result": f"Результат {n}",
            }]

        with tempfile.TemporaryDirectory() as debug_dir:
            cases, info = generate_test_cases_chunked(
                plan,
                cleaned_prompt="Сгенерируй тест-кейсы",
                requirements_placeholders=[],
                templates_placeholders=[],
                templates_text="",
                project_id="default",
                build_smart_prompt_engine=_fake_engine,
                simulate_neural_network_processing=simulate,
                debug_run_dir=debug_dir,
            )
            assert info["chunks_total"] == len(plan.chunks)
            assert info["chunks_ok"] == len(plan.chunks)
            assert len(cases) == len(plan.chunks)
            assert len(calls) == len(plan.chunks)
            assert all(call[3] is True for call in calls)
            assert os.path.isfile(os.path.join(debug_dir, "chunks_manifest.json"))
            assert os.path.isfile(os.path.join(debug_dir, "chunk_1_request.json"))
            assert os.path.isfile(os.path.join(debug_dir, "chunk_1_response.json"))


def test_filter_invalid_english_priority_cases_for_russian_chunk():
    cases = [
        {
            "Name": "Check_Acceptance_of_Applications_for_Action",
            "Status": "Critical",
            "Step": "1. Navigate to the page.",
            "Expected Result": "The page is opened.",
        },
        {
            "Name": "Основные требования",
            "Status": "Approved",
            "Step": "Проверить, что акция доступна.",
            "Expected Result": "Акция доступна.",
        },
    ]

    out, warning = _filter_invalid_chunk_cases(cases, "Основные требования Реализовать акцию.")

    assert len(out) == 1
    assert out[0]["Name"] == "Основные требования"
    assert "отфильтровано" in warning


def test_filter_keeps_russian_cases_with_priority_status():
    cases = [
        {
            "Name": "Тест-кейс 1: Проверка условий Акции",
            "Status": "Critical",
            "Step": "Проверить подключение акции в Система 1.",
            "Expected Result": "Акция доступна.",
        },
        {
            "Name": "Тест-кейс 2: Проверка таблицы",
            "Status": "High",
            "Step": "Проверить значения в таблице.",
            "Expected Result": "Значения корректны.",
        },
    ]

    out, warning = _filter_invalid_chunk_cases(cases, "Основные требования Реализовать акцию.")

    assert len(out) == 2
    assert all(case["Status"] == "Approved" for case in out)
    assert warning == ""


def test_filter_invalid_removes_cases_without_steps_or_expected_result():
    cases = [
        {"Name": "#1: Wi-Fi роутер", "Status": "Approved", "Step": "", "Expected Result": ""},
        {"Name": "Основные требования", "Status": "Approved", "Step": "Проверить акцию", "Expected Result": "Акция доступна"},
    ]

    out, warning = _filter_invalid_chunk_cases(cases, "Основные требования Реализовать акцию.")

    assert len(out) == 1
    assert out[0]["Name"] == "Основные требования"
    assert "отфильтровано" in warning


if __name__ == "__main__":
    test_generate_two_chunks()
    print("OK")

