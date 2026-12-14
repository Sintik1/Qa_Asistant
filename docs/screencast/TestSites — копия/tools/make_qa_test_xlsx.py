"""
Генерация единого файла тест-кейсов для импорта в Test IT.

Источник: tests/FULL_REGRESSION.md (+ опциональные доп. кейсы).
Результат: tests/QA_ASSISTANT_TEST_IT.xlsx

Запуск:
    python tools/make_qa_test_xlsx.py
"""
from __future__ import annotations

import os
import re
from datetime import date

import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REGRESSION_MD = os.path.join(ROOT, "tests", "FULL_REGRESSION.md")
OUT_PATH = os.path.join(ROOT, "tests", "QA_ASSISTANT_TEST_IT.xlsx")

# ID тест-кейса: INF-01, HLD-TC-01, AUTH-30 …
CASE_ID_RE = re.compile(r"^[A-Z]+(?:-[A-Z]+)*-\d+[a-z]?$")

# Доп. кейсы, которых нет в FULL_REGRESSION.md
EXTRA_CASES = [
    {
        "id": "CHK-07",
        "section": "CHK / Chunking",
        "title": "Предупреждение при обрезке по лимиту чанков",
        "priority": "Medium",
        "type": "E2E",
        "route": "POST /process",
        "preconditions": "Очень большой документ (> CHUNK_MAX_COUNT_CAP × CHUNK_TARGET_CHARS).",
        "steps": "1. Отправить документ на обработку.\n2. Проверить processing.warnings в ответе /process.",
        "expected": "warnings содержит сообщение об обрезке; обработаны первые N чанков (cap=40 по умолчанию).",
        "autotest": "",
    },
    {
        "id": "INF-01b",
        "section": "INF / Инфраструктура",
        "title": "Healthcheck — статус doc_reader",
        "priority": "Medium",
        "type": "API",
        "route": "GET /health",
        "preconditions": "Приложение запущено.",
        "steps": "1. GET /health\n2. Проверить поле doc_reader в JSON.",
        "expected": "HTTP 200; status=ok; doc_reader.available=true/false (sharepoint-to-text).",
        "autotest": "tests/test_api_smoke.py::test_health_smoke",
    },
]

SECTION_ORDER = [
    "INF", "NAV", "AUTH", "TC", "CHK", "HLD", "RA", "LIB", "LRN", "CTX",
    "DOC", "ERR", "LEO", "CSV", "DATA", "AUTO", "NFR",
]


def _clean_md(text: str) -> str:
    text = re.sub(r"`([^`]+)`", r"\1", text or "")
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = text.replace("\r\n", "\n").strip()
    return text


def _parse_section_header(line: str) -> tuple[str, str]:
    # ## 1) Инфраструктура (INF)  |  ## 4.1) Chunking (CHK)
    m = re.match(r"^##\s+[\d.]+\)\s+(.+?)(?:\s+\(([A-Z0-9]+)\))?\s*$", line.strip())
    if not m:
        return "", ""
    name = m.group(1).strip()
    code = (m.group(2) or "").strip()
    return code, name


def _extract_field(block: str, names: list[str]) -> str:
    for name in names:
        pattern = rf"\*\*{re.escape(name)}:\*\*\s*(.*?)(?=\n\*\*|\n---|\Z)"
        m = re.search(pattern, block, flags=re.DOTALL | re.IGNORECASE)
        if m:
            return _clean_md(m.group(1).strip())
    return ""


def _extract_bullets_after_expected(block: str) -> str:
    m = re.search(r"\*\*Ожидаемый результат:\*\*\s*\n((?:- .+\n?)+)", block, flags=re.IGNORECASE)
    if m:
        lines = [_clean_md(x.lstrip("- ").strip()) for x in m.group(1).splitlines() if x.strip()]
        return "\n".join(lines)
    return ""


def _merge_expected(block: str) -> str:
    expected = _extract_field(block, ["Ожидаемый результат", "Ожидаемое"])
    bullets = _extract_bullets_after_expected(block)
    if expected and bullets:
        if bullets not in expected:
            return f"{expected}\n{bullets}"
        return expected
    return expected or bullets


def _infer_route(title: str, body: str) -> str:
    explicit = _extract_field(body, ["Маршрут"])
    if explicit:
        return explicit
    for text in (title, body):
        m = re.search(r"`((?:GET|POST|PUT|DELETE|PATCH)\s+[^`]+)`", text)
        if m:
            return m.group(1).strip()
    return ""


def _case_sort_prefix(case_id: str) -> str:
    if case_id.startswith("HLD-"):
        return "HLD"
    m = re.match(r"^([A-Z]+)", case_id)
    return m.group(1) if m else case_id


def _case_sort_number(case_id: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", case_id)
    return tuple(int(p) for p in parts) if parts else (0,)


def _build_section_index(content: str) -> list[tuple[int, str, str]]:
    index: list[tuple[int, str, str]] = []
    for line_no, line in enumerate(content.splitlines()):
        code, name = _parse_section_header(line)
        if code:
            index.append((line_no, code, name))
    return index


def _section_at_line(index: list[tuple[int, str, str]], line_no: int) -> tuple[str, str]:
    code, name = "", "Общее"
    for sec_line, sec_code, sec_name in index:
        if sec_line <= line_no:
            code, name = sec_code, sec_name
        else:
            break
    return code, name


def _parse_cases_from_markdown(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        content = f.read()

    section_index = _build_section_index(content)
    lines = content.splitlines()

    cases = []
    for line_no, line in enumerate(lines):
        m = re.match(r"^###\s+([A-Z]+(?:-[A-Z]+)*-\d+[a-z]?):\s*(.+)$", line.strip())
        if not m:
            continue

        case_id = m.group(1)
        if not CASE_ID_RE.match(case_id):
            continue

        title = m.group(2).strip()
        body_lines = []
        idx = line_no + 1
        while idx < len(lines) and not lines[idx].startswith("### "):
            body_lines.append(lines[idx])
            idx += 1
        body = "\n".join(body_lines)

        sec_code, sec_name = _section_at_line(section_index, line_no)

        priority = _extract_field(body, ["Приоритет"])
        if "|" in priority:
            priority = priority.split("|", 1)[0].strip()

        case_type = _extract_field(body, ["Тип"])
        if "|" in case_type:
            case_type = case_type.split("|", 1)[0].strip()

        preconditions = _extract_field(body, ["Предусловие", "Предусловия", "Условие"])
        steps = _extract_field(body, ["Шаги", "Шаг"])
        expected = _merge_expected(body)

        locators = _extract_field(body, ["Локаторы", "Локатор"])
        autotest = _extract_field(body, ["Автотест", "Автотест (mock)"])
        fr_m = re.search(r"\*\*FR:\*\*\s*([^\n|]+)", body)
        fr = fr_m.group(1).strip() if fr_m else ""
        route = _infer_route(title, body)
        see_also = _extract_field(body, ["См."])

        description_parts = []
        if fr:
            description_parts.append(f"Требование: {fr}")
        if locators:
            description_parts.append(f"Локаторы: {locators}")
        if route and route not in title:
            description_parts.append(f"Маршрут: {route}")
        if see_also:
            description_parts.append(f"См. также: {see_also}")
        description = "\n".join(description_parts)

        if not steps:
            steps = (
                f"1. Открыть tests/FULL_REGRESSION.md.\n"
                f"2. Найти кейс {case_id}.\n"
                f"3. Выполнить шаги по описанию в документе."
            )

        if not expected:
            expected = f"Поведение соответствует кейсу {case_id} в tests/FULL_REGRESSION.md."

        section = f"{sec_code} / {sec_name}" if sec_code else sec_name or "Общее"

        cases.append(
            {
                "id": case_id,
                "section": section,
                "title": title,
                "name": f"{case_id}: {title}",
                "description": description,
                "preconditions": preconditions,
                "steps": steps,
                "expected": expected,
                "priority": priority or "Medium",
                "type": case_type or "Manual",
                "route": route,
                "autotest": autotest,
            }
        )

    return cases


def _to_testit_row(case: dict) -> dict:
    name = case.get("name") or case.get("title", "")
    if not str(name).startswith(case["id"]):
        name = f"{case['id']}: {name}"

    priority_map = {
        "Critical": "Высокий",
        "High": "Высокий",
        "Medium": "Средний",
        "Low": "Низкий",
        "Info": "Низкий",
    }
    raw_priority = case.get("priority", "Medium")
    priority_ru = priority_map.get(raw_priority, raw_priority)

    return {
        "ID": case["id"],
        "Секция": case["section"],
        "Наименование": name,
        "Описание": case.get("description", ""),
        "Предусловия": case.get("preconditions", ""),
        "Шаги": case.get("steps", ""),
        "Ожидаемый результат": case.get("expected", ""),
        "Приоритет": priority_ru,
        "Приоритет (EN)": raw_priority,
        "Тип": case.get("type", "Manual"),
        "Маршрут": case.get("route", ""),
        "Автотест": case.get("autotest", ""),
    }


def main():
    if not os.path.exists(REGRESSION_MD):
        raise FileNotFoundError(REGRESSION_MD)

    cases = _parse_cases_from_markdown(REGRESSION_MD)

    # Добавить extra, если ID ещё нет
    existing_ids = {c["id"] for c in cases}
    for extra in EXTRA_CASES:
        if extra["id"] not in existing_ids:
            extra_row = dict(extra)
            extra_row.setdefault("name", f"{extra['id']}: {extra.get('title', '')}")
            cases.append(extra_row)

    def sort_key(c: dict):
        prefix = _case_sort_prefix(c["id"])
        try:
            p = SECTION_ORDER.index(prefix)
        except ValueError:
            p = 99
        return (p, _case_sort_number(c["id"]), c["id"])

    cases.sort(key=sort_key)
    rows = [_to_testit_row(c) for c in cases]

    meta = [
        {"Параметр": "Проект", "Значение": "QA Assistant (TestSites)"},
        {"Параметр": "Источник", "Значение": "tests/FULL_REGRESSION.md"},
        {"Параметр": "Версия регресса", "Значение": "2026-06-17"},
        {"Параметр": "Дата генерации", "Значение": date.today().isoformat()},
        {"Параметр": "Всего тест-кейсов", "Значение": str(len(rows))},
        {"Параметр": "Файл", "Значение": os.path.basename(OUT_PATH)},
        {
            "Параметр": "Импорт в Test IT",
            "Значение": (
                "1) Библиотека тестов → Импорт → Excel (.xlsx). "
                "2) Лист «Тест-кейсы». "
                "3) Сопоставить колонки: Секция → папка/раздел; Наименование → название; "
                "Предусловия; Шаги; Ожидаемый результат; Приоритет; Описание (опционально). "
                "4) ID — внешний идентификатор или комментарий."
            ),
        },
        {
            "Параметр": "Перегенерация",
            "Значение": "python tools/make_qa_test_xlsx.py",
        },
    ]

    df_cases = pd.DataFrame(rows)
    df_meta = pd.DataFrame(meta)

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with pd.ExcelWriter(OUT_PATH, engine="openpyxl") as writer:
        df_cases.to_excel(writer, index=False, sheet_name="Тест-кейсы")
        df_meta.to_excel(writer, index=False, sheet_name="Инструкция")

    print(f"Создано: {OUT_PATH}")
    print(f"Тест-кейсов: {len(rows)}")


if __name__ == "__main__":
    main()
