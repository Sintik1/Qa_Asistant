import re

from core.text_sections import infer_table_caption, shorten_display_title

_SCENARIO_TABLE_HEADERS = {
    "действующие лица",
    "диаграмма",
    "шаг",
    "описание",
    "оператор",
    "объекты взаимодействия",
    "примечание",
    "критерий успешности",
    "предусловия",
    "инициируется",
    "шаги сценария",
    "расширение/примечание/пример",
}


def is_scenario_layout_table(meta):
    """Таблицы сценариев/диаграмм — не матрицы требований; не строим table-driven кейсы."""
    headers = [str(h or "").strip().lower() for h in (meta or {}).get("headers") or []]
    if not headers:
        return False
    if any(h in _SCENARIO_TABLE_HEADERS for h in headers):
        return True
    if len(headers) == 2 and headers[0] in _SCENARIO_TABLE_HEADERS:
        return True
    title = str((meta or {}).get("title") or "").lower()
    if "шаги сценария" in title or title.startswith("диаграмма"):
        return True
    return False


def consolidate_table_test_cases(test_cases, tables_meta=None):
    """Склеивает кейсы по строкам таблиц в один кейс на таблицу (защитная пост-обработка).
    Если переданы tables_meta (из требований), используем их для точного матчингa по кодам строк.
    """
    if not test_cases:
        return test_cases

    tables_meta = tables_meta or []

    def detect_table_id(tc):
        name = str(tc.get("Name", "") or "")
        step = str(tc.get("Step", "") or "")
        expected = str(tc.get("Expected Result", "") or "")
        blob = f"{name} {step} {expected}"

        m = re.search(r"TABLE_(\d+)_ROW_\d+", blob, flags=re.IGNORECASE)
        if m:
            return m.group(1)

        m = re.search(r"(?:таблиц[аы]|table)\s*([0-9]+)", blob, flags=re.IGNORECASE)
        if m:
            return m.group(1)

        return None

    def match_table_by_meta(tc):
        blob = f"{tc.get('Name','')} {tc.get('Step','')} {tc.get('Expected Result','')}".lower()
        for meta in tables_meta:
            for key in meta.get("first_col_values", [])[:200]:
                if key and str(key).lower() in blob:
                    return str(meta.get("table_number"))
        return None

    grouped = {}
    passthrough = []

    for tc in test_cases:
        table_id = detect_table_id(tc) or match_table_by_meta(tc)
        if not table_id:
            passthrough.append(tc)
            continue
        grouped.setdefault(table_id, []).append(tc)

    result = passthrough[:]
    for table_id, cases in grouped.items():
        if len(cases) == 1:
            result.append(cases[0])
            continue

        table_title = None
        table_first_col = []
        for meta in tables_meta:
            if str(meta.get("table_number")) == str(table_id):
                table_title = meta.get("title")
                table_first_col = meta.get("first_col_values", []) or []
                break
        if not table_title:
            table_title = f"Таблица {table_id}"

        status = "Approved"
        if any(str(c.get("Status", "")).lower() == "error" for c in cases):
            status = "Error"

        def row_order_key(c):
            blob = f"{c.get('Name','')} {c.get('Step','')} {c.get('Expected Result','')}".lower()
            for i, key in enumerate(table_first_col[:200]):
                if key and str(key).lower() in blob:
                    return i
            return 10 ** 9

        ordered_cases = sorted(cases, key=row_order_key)

        for c in ordered_cases:
            step = str(c.get("Step", "") or "").strip()
            exp = str(c.get("Expected Result", "") or "").strip()
            if not step and not exp:
                continue
            result.append({
                "Name": table_title,
                "Status": status,
                "Step": step,
                "Expected Result": exp,
            })

    return result


def build_table_driven_test_cases(tables_meta):
    """Строит тест-кейсы напрямую из таблиц требований:
    - 1 таблица = 1 Name
    - каждая строка таблицы = отдельная строка CSV (Step/Expected Result)
    """
    out = []
    for meta in (tables_meta or []):
        if is_scenario_layout_table(meta):
            continue
        title = infer_table_caption(
            meta.get("title"),
            table_number=meta.get("table_number"),
            section_title=meta.get("section_title") or "",
        )
        section_title = shorten_display_title(meta.get("section_title") or "")
        table_number = meta.get("table_number")
        if section_title:
            prefix = f"Таблица {table_number} из раздела" if table_number else "Таблица из раздела"
            name = shorten_display_title(f"{prefix} {section_title}")
        elif title:
            prefix = f"Таблица {table_number}" if table_number else "Таблица"
            name = shorten_display_title(f"{prefix}: {title}")
        else:
            name = shorten_display_title(title)
        headers = meta.get("headers") or []
        rows = meta.get("data_rows") or []
        if not rows:
            continue

        norm_headers = [str(h or "").strip() for h in headers]

        for row_idx, r in enumerate(rows, start=1):
            row_cells = list(r) + (["-"] * max(0, len(norm_headers) - len(r)))
            row_cells = row_cells[:len(norm_headers)] if norm_headers else list(r)

            if norm_headers:
                parts = []
                for h, v in zip(norm_headers, row_cells):
                    if not h:
                        continue
                    val = str(v if v is not None else "").strip()
                    if not val:
                        val = "-"
                    parts.append(f"{h}={val}")
                step_text = "Проверить соответствие строки таблицы: " + "; ".join(parts)
            else:
                step_text = "Проверить соответствие строки таблицы: " + "; ".join([str(x) for x in row_cells])

            out.append({
                "Name": name,
                "Status": "Approved",
                "Step": step_text,
                "Expected Result": "Значения отображаются/применяются в системе строго согласно строке таблицы.",
                "requirement_ids": [f"TABLE_{table_number}_ROW_{row_idx}"],
            })
    return out


def remove_ai_table_row_cases(ai_cases, tables_meta):
    """Удаляет из ответа ИИ те кейсы, которые явно относятся к строкам таблиц (чтобы не было дублей)."""
    if not ai_cases:
        return []
    keys = set()
    table_numbers = {str(meta.get("table_number")) for meta in (tables_meta or []) if meta.get("table_number")}
    for meta in (tables_meta or []):
        for k in (meta.get("first_col_values") or [])[:300]:
            if k:
                keys.add(str(k).lower())
    if not keys and not table_numbers:
        return ai_cases

    table_field_name_re = re.compile(
        r"^\s*(?:#\d+|id\s*:|id=|group=|код(?:\s+об-я|\s+продукта)?=|"
        r"вход\\?выход=|тип\s+группы=|оборудование=)",
        re.IGNORECASE,
    )

    filtered = []
    for tc in ai_cases:
        name = str(tc.get("Name", "") or "")
        step = str(tc.get("Step", "") or "")
        expected = str(tc.get("Expected Result", "") or "")
        blob = f"{name} {step} {tc.get('Expected Result','')}".lower()
        if table_field_name_re.search(name):
            continue
        if not step.strip() and not expected.strip() and re.match(r"^\s*#", name):
            continue
        table_name_match = re.search(r"\bтаблиц[аы]?\s*(\d+)\b", name, flags=re.IGNORECASE)
        if not table_name_match:
            table_name_match = re.fullmatch(r"\s*TABLE_(\d+)\s*", name, flags=re.IGNORECASE)
        if table_name_match and table_name_match.group(1) in table_numbers:
            continue

        looks_like_table_row_case = "проверить соответствие строки таблицы" in step.lower()
        if not looks_like_table_row_case:
            filtered.append(tc)
            continue

        if any(k in blob for k in keys):
            continue
        filtered.append(tc)
    return filtered
