"""Парсинг ответа предоценки требований.

Промпты и HTTP-запрос в Leopold — integrations/leopold_assessment_client.py
"""

import json
import re

# Заголовки разделов для UI и текстового отчёта
ISSUE_SECTION_TITLES = {
    "unclear": "Неясные формулировки",
    "incomplete": "Полнота и согласованность",
    "duplicates": "Дубли и пропуски",
    "missing": "Пропуски",
    "contradictions": "Противоречия и ошибки",
}

CLASSIFICATION_SECTION_TITLES = {
    "functional": "Функциональные требования",
    "non_functional": "Нефункциональные требования",
}

_ALT_ISSUE_FIELDS = {
    "unclear_formulations": "unclear",
    "completeness_and_consistency": "incomplete",
    "duplicates_and_gaps": "duplicates",
    "gaps": "missing",
    "missing": "missing",
    "contradictions_and_errors": "contradictions",
}

_MD_SECTION_PATTERNS = {
    "unclear": [
        r"неясные\s+формулировки",
    ],
    "incomplete": [
        r"полнота\s+и\s+согласованность",
    ],
    "duplicates": [
        r"дубли\s+и\s+пропуски",
    ],
    "contradictions": [
        r"противоречия\s+и\s+ошибки",
    ],
    "functional": [
        r"функциональные\s+требования",
        r"классификация\s+требований",
    ],
    "non_functional": [
        r"нефункциональные\s+требования",
    ],
}


def _strip_json_fences(text):
    cleaned = str(text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```[\s\S]*$", "", cleaned)
    return cleaned.strip()


def _repair_json_text(text):
    """Убирает типичные ошибки JSON от LLM (хвостовые запятые)."""
    cleaned = str(text or "").strip()
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    return cleaned


def _extract_balanced_json(text, start_index=0):
    """Извлекает сбалансированный JSON-объект из текста."""
    text = str(text or "")
    start = text.find("{", start_index)
    if start < 0:
        return None

    depth = 0
    in_string = False
    escape = False

    for idx in range(start, len(text)):
        char = text[idx]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start: idx + 1]
    return None


def _json_candidates(raw_text):
    text = str(raw_text or "").strip()
    candidates = []

    for match in re.finditer(r"```(?:json)?", text, re.IGNORECASE):
        balanced = _extract_balanced_json(text, match.end())
        if balanced:
            candidates.append(balanced)

    pos = 0
    while True:
        balanced = _extract_balanced_json(text, pos)
        if not balanced:
            break
        candidates.append(balanced)
        pos = text.find(balanced, pos) + len(balanced)
        if pos <= 0:
            break

    candidates.append(text)
    candidates.append(_strip_json_fences(text))

    seen = set()
    unique = []
    for candidate in candidates:
        candidate = _repair_json_text((candidate or "").strip())
        if candidate and candidate not in seen:
            seen.add(candidate)
            unique.append(candidate)
    return unique


def _as_text_items(items):
    result = []
    for item in items or []:
        if isinstance(item, str) and item.strip():
            result.append({"ref": "—", "text": item.strip(), "recommendation": ""})
        elif isinstance(item, dict):
            result.append({
                "ref": str(item.get("ref") or "—"),
                "text": str(item.get("text") or item.get("description") or "").strip(),
                "recommendation": str(item.get("recommendation") or "").strip(),
            })
    return [item for item in result if item.get("text")]


def _as_requirement_items(items, prefix="FR"):
    result = []
    for index, item in enumerate(items or [], start=1):
        if isinstance(item, str) and item.strip():
            result.append({
                "id": f"{prefix}-{index}",
                "title": "",
                "description": item.strip(),
            })
        elif isinstance(item, dict):
            result.append({
                "id": str(item.get("id") or f"{prefix}-{index}"),
                "title": str(item.get("title") or "").strip(),
                "description": str(item.get("description") or item.get("text") or "").strip(),
            })
    return [item for item in result if item.get("description") or item.get("title")]


def _round_days(value):
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return 0.0


def _map_testing_estimation(testing):
    if not isinstance(testing, dict):
        return None

    base_days = _round_days(testing.get("base_days") or 0)
    buffer_days = _round_days(testing.get("buffer_days") or 0)
    total_with_buffer = _round_days(testing.get("total_days") or 0)

    if total_with_buffer <= 0 and (base_days > 0 or buffer_days > 0):
        total_with_buffer = _round_days(base_days + buffer_days)

    if base_days <= 0 and total_with_buffer > 0 and buffer_days > 0:
        base_days = _round_days(max(total_with_buffer - buffer_days, 0))
    elif base_days <= 0 and total_with_buffer > 0:
        base_days = total_with_buffer

    if base_days <= 0 and buffer_days <= 0 and total_with_buffer <= 0:
        return None

    buffer_percent = 30
    if base_days > 0 and buffer_days > 0:
        buffer_percent = int(round(buffer_days / base_days * 100))

    breakdown = []
    if base_days > 0:
        breakdown.append({
            "area": "Основное тестирование",
            "days": base_days,
            "complexity": "medium",
            "notes": "Базовая оценка от нейросети",
        })
    if buffer_days > 0:
        breakdown.append({
            "area": f"Запас ({buffer_percent}%)",
            "days": buffer_days,
            "complexity": "low",
            "notes": "Резерв на риски и доработки",
        })

    return {
        "breakdown": breakdown,
        "base_days": base_days,
        "buffer_days": buffer_days,
        "total_days": base_days,
        "buffer_percent": buffer_percent,
        "total_with_buffer_days": total_with_buffer,
    }


def _extract_embedded_analysis(data):
    """Разворачивает вложенный analysis или одиночный testing_estimation."""
    if not isinstance(data, dict):
        return data

    if isinstance(data.get("analysis"), dict):
        return data

    if any(key in data for key in _ALT_ISSUE_FIELDS) or "testing_estimation" in data:
        return {
            "language_detected": data.get("language_detected", "unknown"),
            "summary": data.get("summary", ""),
            "analysis": data,
        }

    if {"base_days", "buffer_days", "total_days"} & set(data.keys()):
        return {
            "language_detected": data.get("language_detected", "unknown"),
            "analysis": {"testing_estimation": data},
        }

    return data


def _coalesce_alternative_schema(data):
    """Приводит альтернативный формат Leopold (analysis.*) к канонической структуре."""
    data = _extract_embedded_analysis(data)
    if not isinstance(data, dict):
        return data

    block = data.get("analysis")
    if not isinstance(block, dict):
        return data

    issues = {key: [] for key in ISSUE_SECTION_TITLES}
    for src_key, dst_key in _ALT_ISSUE_FIELDS.items():
        items = _as_text_items(block.get(src_key))
        if items:
            issues[dst_key].extend(items)

    canonical_issues = block.get("issues")
    if isinstance(canonical_issues, dict):
        for src_key, dst_key in (
            ("unclear", "unclear"),
            ("incomplete", "incomplete"),
            ("duplicates", "duplicates"),
            ("missing", "missing"),
            ("contradictions", "contradictions"),
        ):
            items = _as_text_items(canonical_issues.get(src_key))
            if items:
                issues[dst_key].extend(items)

    classification = {
        "functional": _as_requirement_items(block.get("functional_requirements"), prefix="FR"),
        "non_functional": _as_requirement_items(block.get("non_functional_requirements"), prefix="NFR"),
    }

    canonical_classification = block.get("classification")
    if isinstance(canonical_classification, dict):
        if not classification["functional"]:
            classification["functional"] = _as_requirement_items(
                canonical_classification.get("functional"), prefix="FR"
            )
        if not classification["non_functional"]:
            classification["non_functional"] = _as_requirement_items(
                canonical_classification.get("non_functional"), prefix="NFR"
            )

    mapped = {
        "summary": str(data.get("summary") or block.get("summary") or "").strip(),
        "language_detected": data.get("language_detected") or block.get("language_detected") or "unknown",
        "issues": issues,
        "classification": classification,
    }

    testing = _map_testing_estimation(block.get("testing_estimation") or block.get("time_estimate"))
    if testing:
        mapped["time_estimate"] = testing

    if isinstance(data.get("issues"), dict):
        for key, items in data["issues"].items():
            if items and not mapped["issues"].get(key):
                mapped["issues"][key] = _as_text_items(items)

    if isinstance(data.get("classification"), dict):
        for key in ("functional", "non_functional"):
            items = data["classification"].get(key) or []
            if items and not mapped["classification"].get(key):
                mapped["classification"][key] = _as_requirement_items(
                    items, prefix="FR" if key == "functional" else "NFR"
                )

    if data.get("time_estimate") and not mapped.get("time_estimate"):
        mapped["time_estimate"] = _map_testing_estimation(data.get("time_estimate")) or data.get("time_estimate")

    return mapped


def _parse_score(data):
    if not isinstance(data, dict):
        return 0

    score = 0
    if isinstance(data.get("analysis"), dict):
        score += 50
        block = data["analysis"]
        for field in _ALT_ISSUE_FIELDS:
            if block.get(field):
                score += 5
        if block.get("functional_requirements") or block.get("non_functional_requirements"):
            score += 10
        if block.get("testing_estimation") or block.get("time_estimate"):
            score += 20
    if isinstance(data.get("issues"), dict) and any(data["issues"].values()):
        score += 15
    if data.get("time_estimate"):
        score += 10
    if data.get("language_detected"):
        score += 1
    if any(key in data for key in ("unclear_formulations", "testing_estimation", "functional_requirements")):
        score += 25
    if {"base_days", "total_days"} & set(data.keys()):
        score += 30
    return score


def _extract_json_object_field(text, field_name):
    """Извлекает JSON-объект по имени поля (сбалансированные фигурные скобки)."""
    match = re.search(rf'"{re.escape(field_name)}"\s*:\s*\{{', str(text or ""), re.IGNORECASE)
    if not match:
        return None
    balanced = _extract_balanced_json(text, match.end() - 1)
    if not balanced:
        return None
    try:
        return json.loads(_repair_json_text(balanced))
    except json.JSONDecodeError:
        return None


def _extract_testing_estimation_regex(text):
    for field_name in ("testing_estimation", "time_estimate"):
        obj = _extract_json_object_field(text, field_name)
        if isinstance(obj, dict) and obj:
            return obj
    return None


def _first_number_match(text, patterns):
    """Возвращает первое число из текста по списку regex-паттернов."""
    source = str(text or "")
    for pattern in patterns:
        match = re.search(pattern, source, re.IGNORECASE | re.MULTILINE)
        if match:
            try:
                return _round_days(match.group(1).replace(",", "."))
            except (TypeError, ValueError, IndexError):
                continue
    return 0.0


def _extract_time_from_plain_text(text):
    """Извлекает base/buffer/total из произвольного текста ответа нейросети."""
    source = str(text or "")
    if not source.strip():
        return None

    base_patterns = [
        r"(?:Основное\s+время|Начальная\s+оценка|Базовая\s+оценка|Начальное\s+время|"
        r"Оценка\s+без\s+запаса|Базовое\s+время)\s*:\s*(\d+(?:[.,]\d+)?)",
        r"(?:Основное\s+время|Начальная\s+оценка|Базовая\s+оценка)\s*[-—]?\s*(\d+(?:[.,]\d+)?)\s+рабоч",
    ]
    buffer_patterns = [
        r"Запас(?:\s*\(?\s*\d+\s*%\s*\)?)?\s*:\s*(\d+(?:[.,]\d+)?)",
        r"Буфер(?:\s*\(?\s*\d+\s*%\s*\)?)?\s*:\s*(\d+(?:[.,]\d+)?)",
        r"Резерв(?:\s*\(?\s*\d+\s*%\s*\)?)?\s*:\s*(\d+(?:[.,]\d+)?)",
    ]
    total_patterns = [
        r"(?:Итого|Итоговая\s+оценка|Общая\s+оценка|Всего|С\s+запасом|Итог)\s*:\s*(\d+(?:[.,]\d+)?)",
        r"(?:Итоговая\s+оценка|Итого)\s*[-—]?\s*(\d+(?:[.,]\d+)?)\s+рабоч",
    ]

    base_days = _first_number_match(source, base_patterns)
    buffer_days = _first_number_match(source, buffer_patterns)
    total_days = _first_number_match(source, total_patterns)

    if base_days <= 0 and buffer_days <= 0 and total_days <= 0:
        return None

    return {
        "base_days": base_days,
        "buffer_days": buffer_days,
        "total_days": total_days,
    }


def _extract_bullets(block_text):
    items = []
    for line in str(block_text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        if re.match(r"^[-*•]\s+", line):
            items.append(re.sub(r"^[-*•]\s+", "", line).strip())
        elif re.match(r"^\d+\.\s+", line) and not line.startswith("7."):
            items.append(re.sub(r"^\d+\.\s+", "", line).strip())
    return [item for item in items if item]


def _find_markdown_section(text, patterns):
    source = str(text or "")
    for pattern in patterns:
        match = re.search(
            rf"(?:\d+\.\s*)?\*\*{pattern}\*\*:?\s*(.*?)(?=(?:\n\d+\.\s*\*\*|\Z))",
            source,
            re.IGNORECASE | re.DOTALL,
        )
        if match:
            return match.group(1).strip()
    return ""


def _extract_balanced_array_at(text, start_index):
    """Извлекает JSON-массив, начиная с символа '['."""
    text = str(text or "")
    start = text.find("[", start_index)
    if start < 0:
        return None

    depth = 0
    in_string = False
    escape = False

    for idx in range(start, len(text)):
        char = text[idx]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(_repair_json_text(text[start: idx + 1]))
                except json.JSONDecodeError:
                    return None
    return None


def _extract_json_array_field(text, field_name):
    match = re.search(rf'"{re.escape(field_name)}"\s*:\s*\[', str(text or ""), re.IGNORECASE)
    if not match:
        return None
    return _extract_balanced_array_at(text, match.end() - 1)


def _extract_loose_analysis_block(text):
    """Достаёт поля analysis.* из сырого текста, даже если целый JSON битый."""
    source = str(text or "")
    block = {}

    for field_name in _ALT_ISSUE_FIELDS.keys():
        values = _extract_json_array_field(source, field_name)
        if values:
            block[field_name] = values

    for field_name in ("functional_requirements", "non_functional_requirements"):
        values = _extract_json_array_field(source, field_name)
        if values:
            block[field_name] = values

    testing = _extract_testing_estimation_regex(source)
    if testing:
        block["testing_estimation"] = testing

    lang_match = re.search(r'"language_detected"\s*:\s*"([^"]+)"', source, re.IGNORECASE)
    language = lang_match.group(1) if lang_match else "unknown"

    if not block:
        return None

    return {
        "language_detected": language,
        "analysis": block,
    }


def _count_analysis_items(analysis):
    if not isinstance(analysis, dict):
        return 0
    issues_count = sum(len(items or []) for items in (analysis.get("issues") or {}).values())
    classification = analysis.get("classification") or {}
    class_count = len(classification.get("functional") or []) + len(classification.get("non_functional") or [])
    return issues_count + class_count


def _merge_normalized_analysis(dst, src):
    """Дополняет анализ недостающими разделами из другого источника."""
    if not isinstance(dst, dict):
        return src
    if not isinstance(src, dict):
        return dst

    if src.get("language_detected") and dst.get("language_detected") in (None, "", "unknown"):
        dst["language_detected"] = src["language_detected"]

    if src.get("summary") and not dst.get("summary"):
        dst["summary"] = src["summary"]

    dst.setdefault("issues", {})
    for key in ISSUE_SECTION_TITLES:
        src_items = (src.get("issues") or {}).get(key) or []
        if not src_items:
            continue
        dst.setdefault("issues", {}).setdefault(key, [])
        existing = {item.get("text") for item in dst["issues"][key]}
        for item in src_items:
            text = item.get("text")
            if text and text not in existing:
                dst["issues"][key].append(item)
                existing.add(text)

    dst.setdefault("classification", {"functional": [], "non_functional": []})
    for key in ("functional", "non_functional"):
        src_items = (src.get("classification") or {}).get(key) or []
        if not src_items:
            continue
        dst["classification"].setdefault(key, [])
        existing = {item.get("description") for item in dst["classification"][key]}
        for item in src_items:
            description = item.get("description")
            if description and description not in existing:
                dst["classification"][key].append(item)
                existing.add(description)

    src_time = src.get("time_estimate") or {}
    dst_time = dst.get("time_estimate") or {}
    if _has_meaningful_time(src_time) and not _has_meaningful_time(dst_time):
        dst["time_estimate"] = src_time

    return dst


def _parse_markdown_fallback(text):
    """Парсит markdown-комментарии Leopold, если JSON неполный или битый."""
    source = str(text or "")
    if not any(
        marker in source
        for marker in ("###", "**Неясные", "**Оценка времени", "**Полнота", "**Дубли", "**Противоречия")
    ):
        return None

    result = {
        "summary": "",
        "language_detected": "ru" if re.search(r"русск", source, re.IGNORECASE) else "unknown",
        "issues": {key: [] for key in ISSUE_SECTION_TITLES},
        "classification": {"functional": [], "non_functional": []},
    }

    for key, patterns in _MD_SECTION_PATTERNS.items():
        if key in ("functional", "non_functional"):
            continue
        block = _find_markdown_section(source, patterns)
        for item in _extract_bullets(block):
            result["issues"][key].append({"ref": "—", "text": item, "recommendation": ""})

    functional_block = _find_markdown_section(source, _MD_SECTION_PATTERNS["functional"])
    for item in _extract_bullets(functional_block):
        result["classification"]["functional"].append({
            "id": f"FR-{len(result['classification']['functional']) + 1}",
            "title": "",
            "description": item,
        })

    non_functional_block = _find_markdown_section(source, _MD_SECTION_PATTERNS["non_functional"])
    for item in _extract_bullets(non_functional_block):
        result["classification"]["non_functional"].append({
            "id": f"NFR-{len(result['classification']['non_functional']) + 1}",
            "title": "",
            "description": item,
        })

    testing = _extract_time_from_plain_text(source)
    if testing:
        mapped = _map_testing_estimation(testing)
        if mapped:
            result["time_estimate"] = mapped

    has_content = (
        any(result["issues"].values())
        or any(result["classification"].values())
        or result.get("time_estimate")
    )
    return result if has_content else None


def _normalize_time_estimate(time_estimate):
    if not isinstance(time_estimate, dict):
        return

    if time_estimate.get("base_days") is not None or time_estimate.get("buffer_days") is not None:
        remapped = _map_testing_estimation({
            "base_days": time_estimate.get("base_days", time_estimate.get("total_days")),
            "buffer_days": time_estimate.get("buffer_days", 0),
            "total_days": time_estimate.get("total_with_buffer_days", time_estimate.get("total_days")),
        })
        if remapped:
            time_estimate.clear()
            time_estimate.update(remapped)
        return

    breakdown = time_estimate.get("breakdown") or []
    if not isinstance(breakdown, list):
        breakdown = []
        time_estimate["breakdown"] = breakdown

    total = _round_days(time_estimate.get("total_days") or 0)
    if total <= 0 and breakdown:
        total = _round_days(sum(float(row.get("days") or 0) for row in breakdown if isinstance(row, dict)))

    buffer_percent = int(time_estimate.get("buffer_percent") or 30)
    time_estimate["total_days"] = total
    time_estimate["buffer_percent"] = buffer_percent

    with_buffer = _round_days(time_estimate.get("total_with_buffer_days") or 0)
    if with_buffer <= 0 and total > 0:
        with_buffer = _round_days(total * (1 + buffer_percent / 100.0))

    time_estimate["total_with_buffer_days"] = with_buffer


def _has_meaningful_time(time_estimate):
    if not isinstance(time_estimate, dict):
        return False
    if time_estimate.get("is_fallback"):
        return False
    return any(
        _round_days(time_estimate.get(key) or 0) > 0
        for key in ("base_days", "buffer_days", "total_days", "total_with_buffer_days")
    ) or bool(time_estimate.get("breakdown"))


def _fallback_time_estimate(analysis):
    """Оценка по умолчанию, если нейросеть не заполнила time_estimate."""
    classification = analysis.get("classification") or {}
    functional = classification.get("functional") or []
    non_functional = classification.get("non_functional") or []
    issues = analysis.get("issues") or {}
    issue_count = sum(len(issues.get(key) or []) for key in issues)

    breakdown = []

    if functional:
        days = max(1.0, round(len(functional) * 0.5, 1))
        breakdown.append({
            "area": "Функциональное тестирование",
            "days": days,
            "complexity": "medium",
            "notes": f"Оценка по {len(functional)} функциональным требованиям",
        })

    if non_functional:
        days = max(0.5, round(len(non_functional) * 0.3, 1))
        breakdown.append({
            "area": "Нефункциональное тестирование",
            "days": days,
            "complexity": "medium",
            "notes": f"Оценка по {len(non_functional)} нефункциональным требованиям",
        })

    if issue_count >= 3:
        breakdown.append({
            "area": "Уточнение и анализ требований",
            "days": min(3.0, round(issue_count * 0.2, 1)),
            "complexity": "high",
            "notes": f"Выявлено {issue_count} проблем в документе",
        })

    if not breakdown:
        breakdown.append({
            "area": "Базовое тестирование",
            "days": 2.0,
            "complexity": "medium",
            "notes": "Оценка по умолчанию (нейросеть не указала детализацию)",
        })

    total = _round_days(sum(float(row.get("days") or 0) for row in breakdown))
    return {
        "breakdown": breakdown,
        "total_days": total,
        "buffer_percent": 30,
        "total_with_buffer_days": _round_days(total * 1.3),
        "is_fallback": True,
    }


def _normalize_analysis_structure(data):
    """Приводит ответ нейросети к единой структуре."""
    if not isinstance(data, dict):
        return data

    data = _extract_embedded_analysis(data)
    if isinstance(data.get("analysis"), dict):
        data = _coalesce_alternative_schema(data)

    empty_time = {
        "breakdown": [],
        "total_days": 0,
        "buffer_percent": 30,
        "total_with_buffer_days": 0,
    }

    data.setdefault("summary", "")
    data.setdefault("language_detected", "unknown")
    data.setdefault("issues", {})
    data.setdefault("classification", {"functional": [], "non_functional": []})
    data.setdefault("time_estimate", dict(empty_time))

    if not isinstance(data.get("issues"), dict):
        data["issues"] = {}
    if not isinstance(data.get("classification"), dict):
        data["classification"] = {"functional": [], "non_functional": []}

    classification = data["classification"]
    classification.setdefault("functional", [])
    classification.setdefault("non_functional", [])

    for key in list(data["issues"].keys()):
        data["issues"][key] = _as_text_items(data["issues"].get(key))

    classification["functional"] = _as_requirement_items(classification.get("functional"), prefix="FR")
    classification["non_functional"] = _as_requirement_items(classification.get("non_functional"), prefix="NFR")

    time_estimate = data.get("time_estimate") or {}
    if not isinstance(time_estimate, dict):
        time_estimate = dict(empty_time)
        data["time_estimate"] = time_estimate

    _normalize_time_estimate(time_estimate)
    return data


def _finalize_time_estimate(analysis, raw_text=""):
    """Достаёт оценку из текста ответа или подставляет fallback."""
    if not isinstance(analysis, dict):
        return analysis

    if not _has_meaningful_time(analysis.get("time_estimate")):
        extracted = _extract_time_from_plain_text(raw_text)
        if extracted:
            mapped = _map_testing_estimation(extracted)
            if mapped:
                analysis["time_estimate"] = mapped

    time_estimate = analysis.get("time_estimate") or {}
    if isinstance(time_estimate, dict):
        _normalize_time_estimate(time_estimate)

    if not _has_meaningful_time(analysis.get("time_estimate")):
        analysis["time_estimate"] = _fallback_time_estimate(analysis)
    else:
        _normalize_time_estimate(analysis["time_estimate"])

    return analysis


def _parse_json_objects(raw_text):
    best_data = None
    best_score = 0

    for candidate in _json_candidates(raw_text):
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        score = _parse_score(data)
        if score > best_score:
            best_score = score
            best_data = data

    if best_data is not None and best_score >= 10:
        return best_data

    testing = _extract_testing_estimation_regex(raw_text)
    if testing:
        wrapped = {
            "language_detected": "unknown",
            "analysis": {"testing_estimation": testing},
        }
        if best_data and isinstance(best_data, dict):
            wrapped["language_detected"] = best_data.get("language_detected", "unknown")
            if isinstance(best_data.get("analysis"), dict):
                wrapped["analysis"] = {**best_data["analysis"], "testing_estimation": testing}
        return wrapped

    return best_data


def parse_assessment_response(raw_input):
    """Парсит JSON/markdown-ответ Леопольда в единую структуру отчёта."""
    if isinstance(raw_input, list) and len(raw_input) == 1:
        raw_input = raw_input[0]
    if isinstance(raw_input, dict):
        raw_text = json.dumps(raw_input, ensure_ascii=False)
    else:
        raw_text = str(raw_input or "").strip()

    empty_time = {
        "breakdown": [],
        "total_days": 0,
        "buffer_percent": 30,
        "total_with_buffer_days": 0,
    }

    if not raw_text:
        return _normalize_analysis_structure({
            "summary": "Пустой ответ от нейросети.",
            "language_detected": "unknown",
            "parse_error": True,
            "issues": {},
            "classification": {"functional": [], "non_functional": []},
            "time_estimate": dict(empty_time),
            "raw_response": "",
        })

    analysis = None

    json_obj = _parse_json_objects(raw_text)
    if json_obj:
        analysis = _normalize_analysis_structure(json_obj)

    loose = _extract_loose_analysis_block(raw_text)
    if loose:
        loose_norm = _normalize_analysis_structure(loose)
        analysis = _merge_normalized_analysis(analysis, loose_norm) if analysis else loose_norm

    markdown_data = _parse_markdown_fallback(raw_text)
    if markdown_data:
        md_norm = _normalize_analysis_structure(markdown_data)
        analysis = _merge_normalized_analysis(analysis, md_norm) if analysis else md_norm

    if analysis and _count_analysis_items(analysis) > 0:
        return _finalize_time_estimate(analysis, raw_text)

    if analysis and _has_meaningful_time(analysis.get("time_estimate")):
        return _finalize_time_estimate(analysis, raw_text)

    if analysis:
        return _finalize_time_estimate(analysis, raw_text)

    return _finalize_time_estimate(_normalize_analysis_structure({
        "summary": "Не удалось распарсить структурированный ответ. Ниже сохранён сырой текст.",
        "language_detected": "unknown",
        "parse_error": True,
        "issues": {},
        "classification": {"functional": [], "non_functional": []},
        "time_estimate": dict(empty_time),
        "raw_response": raw_text,
    }), raw_text)
