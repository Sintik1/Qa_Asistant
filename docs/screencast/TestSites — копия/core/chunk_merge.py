"""Склейка и дедупликация тест-кейсов из нескольких чанков."""
import re

from core.coverage_matcher import extract_requirement_ids_from_case
from core.text_sections import is_requirement_paragraph, shorten_display_title

_SECTION_TITLE_MAX = 100
_GENERIC_SECTION_RE = re.compile(r"^Раздел\s+\d+$", re.IGNORECASE)
_AI_ID_NAME_RE = re.compile(
    r"^(?:S\d+(?:\.\d+)*|\d+(?:\.\d+)*|TABLE_\d+)$",
    re.IGNORECASE,
)


def _short_section_title(title, max_len=_SECTION_TITLE_MAX):
    text = str(title or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def _normalize(value):
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _tokens(value):
    return set(re.findall(r"[a-zа-яё0-9]{3,}", _normalize(value), flags=re.IGNORECASE))


def _case_blob(case):
    return " ".join(
        str(case.get(k, "") or "")
        for k in ("Name", "Step", "Expected Result")
    )


def filter_incomplete_test_cases(cases, return_stats=False):
    """Удаляет кейсы без обязательных Step или Expected Result."""
    filtered = []
    removed = 0
    for case in cases or []:
        if not isinstance(case, dict):
            removed += 1
            continue
        step = str(case.get("Step") or "").strip()
        expected = str(case.get("Expected Result") or "").strip()
        if not step or not expected:
            removed += 1
            continue
        filtered.append(case)
    stats = {"incomplete_removed": removed}
    return (filtered, stats) if return_stats else filtered


def _intent_type(case):
    blob = _normalize(_case_blob(case))
    if any(k in blob for k in ("ошиб", "некоррект", "невалид", "отказ", "нельзя", "запрещ")):
        return "negative"
    if any(k in blob for k in ("границ", "миним", "максим", "пуст", "обязател")):
        return "boundary"
    if any(k in blob for k in ("интеграц", "api", "асрз", "crm", "передач", "синхрон")):
        return "integration"
    return "positive"


def _requirement_key(case):
    ids = case.get("requirement_ids") or extract_requirement_ids_from_case(case)
    ids = tuple(sorted(str(i) for i in ids if i))
    if not ids:
        return None
    return ids, _intent_type(case)


def _is_table_driven_case(case):
    return "проверить соответствие строки таблицы" in str(case.get("Step") or "").lower()


def _similar_enough(left, right, threshold=0.72):
    lt = _tokens(_case_blob(left))
    rt = _tokens(_case_blob(right))
    if not lt or not rt:
        return False
    return len(lt & rt) / max(min(len(lt), len(rt)), 1) >= threshold


def _strip_bracket_prefix(name):
    """Убирает префикс [Раздел] / [Заголовок] в начале Name."""
    text = str(name or "").strip()
    if text.startswith("[") and "]" in text[:120]:
        end = text.index("]")
        return text[end + 1 :].strip()
    return text


def dedupe_test_cases(cases, return_stats=False):
    """Убирает дубликаты по Name+Step+Expected; оставляет более длинный Step."""
    if not cases:
        return ([], {"exact_removed": 0, "requirement_removed": 0}) if return_stats else []

    best = {}
    order = []
    exact_removed = 0
    for case in cases:
        if not isinstance(case, dict):
            continue
        key = (
            _normalize(case.get("Name")),
            _normalize(case.get("Step")),
            _normalize(case.get("Expected Result")),
        )
        if not any(key):
            order.append(case)
            continue
        prev = best.get(key)
        if not prev:
            best[key] = case
            order.append(key)
            continue
        if len(str(case.get("Step") or "")) > len(str(prev.get("Step") or "")):
            best[key] = case
        exact_removed += 1

    result = []
    seen_keys = set()
    for item in order:
        if isinstance(item, dict):
            result.append(item)
        elif item in best and item not in seen_keys:
            result.append(best[item])
            seen_keys.add(item)

    # Второй проход: похожие кейсы на один requirement_id и один тип проверки.
    deduped = []
    requirement_removed = 0
    for case in result:
        if _is_table_driven_case(case):
            deduped.append(case)
            continue
        req_key = _requirement_key(case)
        if not req_key:
            deduped.append(case)
            continue
        duplicate_idx = None
        for idx, existing in enumerate(deduped):
            if _requirement_key(existing) == req_key and _similar_enough(existing, case):
                duplicate_idx = idx
                break
        if duplicate_idx is None:
            deduped.append(case)
            continue
        requirement_removed += 1
        if len(str(case.get("Step") or "")) > len(str(deduped[duplicate_idx].get("Step") or "")):
            deduped[duplicate_idx] = case

    stats = {
        "exact_removed": exact_removed,
        "requirement_removed": requirement_removed,
    }
    return (deduped, stats) if return_stats else deduped


def group_test_cases_by_name(cases, return_stats=False):
    """Склеивает строки с одинаковым Name в один кейс с несколькими Step/Expected."""
    if not cases:
        stats = {"merged_cases": 0, "merged_steps": 0}
        return ([], stats) if return_stats else []

    grouped = {}
    order = []
    merged_steps = 0

    for case in cases or []:
        if not isinstance(case, dict):
            continue
        name = str(case.get("Name") or "").strip()
        if not name:
            order.append(case)
            continue

        key = _normalize(name)
        step = str(case.get("Step") or "").strip()
        expected = str(case.get("Expected Result") or "").strip()
        pair_key = (_normalize(step), _normalize(expected))
        has_content = bool(step or expected)

        if key not in grouped:
            updated = dict(case)
            updated["Name"] = name
            updated["Step"] = step
            updated["Expected Result"] = expected
            grouped[key] = {
                "case": updated,
                "pairs": {pair_key} if has_content else set(),
                "steps": [step] if step else [],
                "expected": [expected] if expected else [],
                "requirement_ids": list(case.get("requirement_ids") or []),
            }
            order.append(key)
            continue

        group = grouped[key]
        if has_content and pair_key not in group["pairs"]:
            group["pairs"].add(pair_key)
            if step:
                group["steps"].append(step)
            if expected:
                group["expected"].append(expected)
            merged_steps += 1

        for req_id in case.get("requirement_ids") or []:
            if req_id and req_id not in group["requirement_ids"]:
                group["requirement_ids"].append(req_id)

    result = []
    for item in order:
        if isinstance(item, dict):
            result.append(item)
            continue
        group = grouped[item]
        updated = dict(group["case"])
        updated["Step"] = "\n".join(group["steps"])
        updated["Expected Result"] = "\n".join(group["expected"])
        if group["requirement_ids"]:
            updated["requirement_ids"] = group["requirement_ids"]
        result.append(updated)

    stats = {
        "merged_cases": len(cases or []) - len(result),
        "merged_steps": merged_steps,
    }
    return (result, stats) if return_stats else result


def _table_name_from_section(section_title, table_id=None):
    title = shorten_display_title(section_title or "раздела")
    prefix = "Таблица из раздела"
    if table_id:
        prefix = f"Таблица {table_id} из раздела"
    return shorten_display_title(f"{prefix} {title}")


def _normalize_chunk_name(name, section_title=""):
    """Короткое Name без префикса [Раздел]: убирает скобки, сокращает абзацы-требования."""
    name = _strip_bracket_prefix(name)
    section_title = str(section_title or "").strip()

    table_match = re.match(r"^TABLE_(\d+)$", str(name or "").strip(), re.IGNORECASE)
    if table_match:
        return _table_name_from_section(section_title, table_match.group(1))

    if _AI_ID_NAME_RE.match(str(name or "").strip()) and section_title:
        return shorten_display_title(section_title)

    if not name:
        if section_title and not _GENERIC_SECTION_RE.match(section_title):
            return shorten_display_title(section_title)
        return name

    if is_requirement_paragraph(name) or len(name) > _SECTION_TITLE_MAX:
        return shorten_display_title(name)
    if len(name) > 80:
        return shorten_display_title(name)
    return name


def apply_section_prefix(cases, section_title):
    """Нормализует Name AI-кейсов из чанка (префикс [Раздел] не добавляется)."""
    out = []
    for case in cases or []:
        if not isinstance(case, dict):
            continue
        name = str(case.get("Name") or "").strip()
        if not name:
            out.append(case)
            continue
        updated = dict(case)
        updated["Name"] = _normalize_chunk_name(name, section_title)
        out.append(updated)
    return out


def merge_chunk_test_cases(table_driven_cases, chunk_results, tables_meta=None):
    """
    chunk_results: list of dicts {title, cases, ok, warning}
    """
    merged = list(table_driven_cases or [])
    warnings = []

    for chunk in chunk_results or []:
        if chunk.get("warning"):
            warnings.append(chunk["warning"])
        if not chunk.get("ok"):
            continue
        cases = apply_section_prefix(chunk.get("cases") or [], chunk.get("title") or "")
        merged.extend(cases)

    merged, dedupe_stats = dedupe_test_cases(merged, return_stats=True)
    if dedupe_stats.get("exact_removed") or dedupe_stats.get("requirement_removed"):
        warnings.append(
            "Дедупликация: удалено "
            f"{dedupe_stats.get('exact_removed', 0)} точных и "
            f"{dedupe_stats.get('requirement_removed', 0)} requirement-aware дублей."
        )
    return merged, warnings
