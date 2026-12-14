"""Индекс требований для трассировки test cases к документу."""
import re

from core.text_sections import (
    extract_section_header_from_block,
    parse_section_header_line,
    shorten_display_title,
    split_into_sections,
)

_REQ_ID_RE = re.compile(
    r"(?:(?<=^)|(?<=\s))"
    r"(?P<id>(?:FR|NFR|REQ|BR|UC)-[A-Za-zА-Яа-я0-9._-]+|\d+(?:\.\d+)*[\.\)])"
    r"\s+",
    re.IGNORECASE,
)
_TESTABLE_HINT_RE = re.compile(
    r"\b(должен|должна|должно|система|пользователь|отображает|передает|"
    r"передаёт|создает|создаёт|создается|заполняет|проверяет|проверка|"
    r"возвращает|сохраняет|реализовать|настроить|добавить|изменить|"
    r"недоступн|доступн|запрещ|отображается|учитываться|предоставляется|"
    r"выполняется|согласование|монтаж|установка|обновление|выбор|"
    r"демонстрация|осуществляется|включает|подключение|формирование)\b",
    re.IGNORECASE,
)
_BULLET_PREFIX_RE = re.compile(r"^[•\-–]\s*", re.UNICODE)
_SECTION_LABEL_WORDS = (
    "требования",
    "настройки",
    "каталог",
    "калькулятор",
    "обработка",
    "планирование",
    "гарантия",
    "информационные сообщения",
)
_LIST_ITEM_HINT_RE = re.compile(
    r"[-–]|опци[яией]|eqtype|opt\d|роутер|модем|оборудован",
    re.IGNORECASE,
)


def normalize_requirement_id(value):
    """Единая форма ID требования для сопоставления."""
    text = str(value or "").strip()
    text = text.rstrip(".)")
    return text.upper() if re.match(r"^[A-Za-z]+-", text) else text


def _looks_like_non_requirement_number(req_id):
    text = normalize_requirement_id(req_id)
    if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{2,4}", text):
        return True
    if text.isdigit() and int(text) > 99:
        return True
    return False


def requirement_anchor(section, text):
    """Fallback-якорь для требований без явного ID."""
    section_part = shorten_display_title(section or "Раздел", max_len=60)
    text_part = shorten_display_title(text or "", max_len=60)
    return f"{section_part}: {text_part}".strip(": ")


def _compact(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _tokens(text):
    return set(re.findall(r"[A-Za-zА-Яа-яЁё0-9]{3,}", str(text or "").lower()))


def _short_text(text, max_len=700):
    compacted = _compact(text)
    if len(compacted) <= max_len:
        return compacted
    return compacted[: max_len - 3].rsplit(" ", 1)[0].rstrip(".,;:") + "..."


def _looks_like_list_item(text):
    value = _compact(text)
    if not value or len(value) > 40 or value.endswith(":"):
        return False
    if _BULLET_PREFIX_RE.match(value):
        return True
    return bool(_LIST_ITEM_HINT_RE.search(value))


def _is_section_title_only(text):
    """Отделяет подписи разделов от проверяемых требований."""
    value = _compact(text)
    if not value:
        return True
    if value.endswith(":") and len(value) <= 100:
        return True
    if _BULLET_PREFIX_RE.match(value):
        return False
    if _looks_like_list_item(value):
        return False
    if value.rstrip().endswith((".", ";", "!", "?")):
        return False
    if _TESTABLE_HINT_RE.search(value):
        return False
    lowered = value.lower()
    if len(value) <= 60 and any(word in lowered for word in _SECTION_LABEL_WORDS):
        return True
    header = parse_section_header_line(value)
    if not header:
        return False
    if len(value) <= 40 and not value.endswith(":"):
        return False
    return True


def _is_testable_requirement(text):
    value = _compact(text)
    if len(value) < 8:
        return False
    if value.endswith(":"):
        return False
    if _is_section_title_only(value):
        return False
    if _BULLET_PREFIX_RE.match(value) or _looks_like_list_item(value):
        return True
    if _TESTABLE_HINT_RE.search(value):
        return True
    return len(value) >= 15


def _iter_section_fragments(section_text):
    """Разбивает секцию на атомарные фрагменты (строки списка, буллеты, абзацы)."""
    raw = str(section_text or "").strip()
    if not raw:
        return

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if len(lines) <= 1:
        yield _compact(raw)
        return

    yielded = False
    for line in lines:
        compact = _compact(line)
        if (
            compact.endswith(":")
            and len(compact) <= 100
            and not _BULLET_PREFIX_RE.match(compact)
        ):
            continue
        if _is_testable_requirement(compact) or _looks_like_list_item(compact):
            yielded = True
            yield compact

    if not yielded:
        yield _compact(raw)


def _iter_numbered_requirements(section_text):
    """Выделяет нумерованные требования внутри секции, даже если абзацы склеены."""
    for section_fragment in _iter_section_fragments(section_text):
        text = _compact(section_fragment)
        if not text:
            continue

        matches = list(_REQ_ID_RE.finditer(text))
        if not matches:
            if _is_testable_requirement(text):
                yield "", text
            continue

        yielded = False
        for idx, match in enumerate(matches):
            req_id = normalize_requirement_id(match.group("id"))
            if _looks_like_non_requirement_number(req_id):
                continue
            start = match.start()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            fragment = text[start:end].strip()
            if not _is_testable_requirement(fragment):
                continue
            yielded = True
            yield req_id, fragment

        if not yielded and _is_testable_requirement(text):
            yield "", text


def build_requirement_index(prose_text="", tables_meta=None):
    """
    Строит реестр проверяемых единиц документа.

    Возвращает list[dict]: id, section, text, source.
    """
    items = []
    current_section = ""
    seen = set()

    for section_idx, section in enumerate(split_into_sections(prose_text), start=1):
        header = extract_section_header_from_block(section)
        if header:
            current_section = header
        elif not current_section:
            current_section = f"Раздел {section_idx}"

        for local_idx, (req_id, req_text) in enumerate(_iter_numbered_requirements(section), start=1):
            source_id = req_id or f"S{section_idx}.{local_idx}"
            normalized_id = normalize_requirement_id(source_id)
            key = ("prose", normalized_id, _compact(req_text).lower()[:180])
            if key in seen:
                continue
            seen.add(key)
            items.append(
                {
                    "id": normalized_id,
                    "section": current_section,
                    "text": _short_text(req_text),
                    "source": "prose",
                    "anchor": requirement_anchor(current_section, req_text),
                }
            )

    for meta in tables_meta or []:
        table_no = meta.get("table_number") or len(items) + 1
        section = meta.get("section_title") or meta.get("title") or f"Таблица {table_no}"
        headers = [str(h or "").strip() for h in (meta.get("headers") or [])]
        for row_idx, row in enumerate(meta.get("data_rows") or [], start=1):
            cells = list(row or [])
            parts = []
            for h, v in zip(headers, cells):
                if h:
                    parts.append(f"{h}={str(v or '').strip() or '-'}")
            if not parts:
                parts = [str(v or "").strip() for v in cells if str(v or "").strip()]
            row_text = "; ".join(parts)
            if not row_text:
                continue
            req_id = f"TABLE_{table_no}_ROW_{row_idx}"
            items.append(
                {
                    "id": req_id,
                    "section": shorten_display_title(section),
                    "text": _short_text(row_text),
                    "source": "table_row",
                    "anchor": requirement_anchor(section, row_text),
                    "table_number": table_no,
                    "row_index": row_idx,
                }
            )

    return items


def requirements_for_text(requirement_index, text, limit=30):
    """Возвращает требования, текст которых относится к текущему чанку."""
    chunk = _compact(text).lower()
    chunk_tokens = _tokens(chunk)
    selected = []
    for req in requirement_index or []:
        req_text = _compact(req.get("text")).lower()
        req_id = str(req.get("id") or "")
        if not req_text:
            continue
        # Короткие числовые ID ("1", "2") слишком часто встречаются в любом чанке.
        # Для них используем только текстовое совпадение/токены, иначе каждый чанк
        # начинает подтягивать первые требования документа.
        id_is_specific = (
            bool(req_id)
            and (
                len(req_id) >= 4
                or "_" in req_id
                or "-" in req_id
                or "." in req_id
                or not req_id.isdigit()
            )
        )
        if id_is_specific and req_id.lower() in chunk:
            selected.append(req)
        elif req_text[:80] and req_text[:80] in chunk:
            selected.append(req)
        elif req.get("source") == "table_row" and req_text[:60] and req_text[:60] in chunk:
            selected.append(req)
        else:
            req_tokens = _tokens(req_text)
            if req_tokens and len(chunk_tokens & req_tokens) >= min(4, len(req_tokens)):
                selected.append(req)
        if len(selected) >= limit:
            break
    return selected


def format_requirements_block(requirements, max_items=25):
    """Компактный блок для prompt: ID + краткий текст требования."""
    if not requirements:
        return ""
    lines = ["=== REQUIREMENTS_IN_THIS_FRAGMENT ==="]
    for req in requirements[:max_items]:
        lines.append(
            f"- {req.get('id')}: [{req.get('source')}] "
            f"{_short_text(req.get('text'), max_len=260)}"
        )
    lines.append("=== END REQUIREMENTS_IN_THIS_FRAGMENT ===")
    return "\n".join(lines)
