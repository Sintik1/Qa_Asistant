"""Подготовка прозы требований: без TABLE_BLOCK, нарезка на секции."""
import re

TABLE_BLOCK_RE = re.compile(
    r"TABLE_BLOCK_BEGIN_\d+.*?TABLE_BLOCK_END_\d+",
    re.DOTALL | re.IGNORECASE,
)


def strip_table_blocks(text):
    """Убирает TABLE_BLOCK_* из текста (таблицы обрабатываются table_engine)."""
    cleaned = TABLE_BLOCK_RE.sub("", str(text or ""))
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def extract_prose_from_requirements(requirements_text):
    return strip_table_blocks(requirements_text)


def clean_prompt_artifacts_from_body(text):
    """Удаляет инструкции prompt-а, если они ошибочно попали в тело требований."""
    value = str(text or "").strip()
    if not value:
        return ""

    shell, body = split_prompt_shell_and_body(value)
    if body and len(body) < len(value):
        return body

    tail_marker = re.search(
        r"(?im)(?:^|\n|\s{2,}|\.\s+)(?:"
        r"основные\s+задачи|формат\s+выходных\s+данных|"
        r"обязательные\s+правила|критерий\s+успешности|"
        r"использовать\s+формальный|тут\s+вставить\s+шаблон|"
        r"name\s+название\s+раздела"
        r")\b",
        value,
    )
    if tail_marker:
        return value[: tail_marker.start()].strip()
    return value


def split_prompt_shell_and_body(prompt):
    """
    Делит промт на короткую инструкцию (shell) и тело для чанкинга.
    Используется, когда большой текст введён в поле промта без файла требований.
    """
    text = str(prompt or "").strip()
    if not text:
        return "", ""

    # UI/cleaning can collapse line breaks, so support both:
    #   "Текст требований\n..."
    #   "... Текст требований Основные требования ..."
    req_marker = re.search(r"(?i)\bт[еeё]кст\s+требований\b", text)
    if not req_marker:
        req_marker = re.search(
            r"(?im)(?:^|\n)\s*(?:требования)\s*(?:\n|$)",
            text,
        )
    if req_marker:
        body_start = req_marker.end()
        tail = text[body_start:]
        tail_marker = re.search(
            r"(?im)(?:^|\n|\s{2,}|\.\s+)?(?:"
            r"основные\s+задачи|формат\s+выходных\s+данных|"
            r"обязательные\s+правила|критерий\s+успешности|"
            r"использовать\s+формальный|тут\s+вставить\s+шаблон|"
            r"name\s+название\s+раздела"
            r")\b",
            tail,
        )
        if tail_marker:
            body = tail[: tail_marker.start()].strip()
            shell = f"{text[: req_marker.start()].strip()}\n\n{tail[tail_marker.start():].strip()}".strip()
        else:
            body = tail.strip()
            shell = text[: req_marker.start()].strip()
        return shell, body

    split_at = text.find("\n\n")
    if split_at != -1:
        return text[:split_at].strip(), text[split_at + 2 :].strip()
    return "", text


_REQ_VERB_RE = re.compile(
    r"\b(добавить|доработать|реализовать|обеспечить|внести|изменить|удалить|"
    r"создать|отображать|передавать|проверить|выполнить|использовать)\b",
    re.IGNORECASE,
)
_SECTION_HEADER_MAX = 100


def parse_section_header_line(line):
    """
    Возвращает заголовок раздела из строки или None.
    Нумерованный абзац-требование (длинный, с глаголами) — не заголовок.
    """
    txt = (line or "").strip()
    if not txt:
        return None
    if len(txt) <= 120 and txt.isupper():
        return txt
    if not re.match(r"^\d", txt) and len(txt) <= _SECTION_HEADER_MAX:
        if re.match(r"^[•\-–]", txt):
            return None
        if txt.rstrip().endswith((".", ";", "!", "?")):
            return None
        if ":" in txt:
            head, tail = [p.strip() for p in txt.split(":", 1)]
            if head and len(head) <= 80 and not _REQ_VERB_RE.search(head):
                if not tail or len(tail) <= 40:
                    return txt.rstrip(":").strip()
                return head
        if txt.endswith(":"):
            return txt.rstrip(":").strip()
        if len(txt) <= 80 and not _REQ_VERB_RE.search(txt):
            if len(txt) <= 40:
                return None
            return txt
    m = re.match(r"^(\d+(?:\.\d+)*)[\.\)]\s+(.+)$", txt)
    if m:
        if len(txt) > _SECTION_HEADER_MAX:
            return None
        if _REQ_VERB_RE.search(m.group(2)) and len(txt) > 60:
            return None
        return txt
    return None


def extract_section_header_from_block(block_text):
    """Первый заголовок раздела в начале блока (абзаца), если есть."""
    for line in str(block_text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        title = parse_section_header_line(line)
        if title:
            return _short_section_title(title)
        break
    return None


def infer_section_title(section_text, fallback_index):
    title = extract_section_header_from_block(section_text)
    if title:
        return title
    return f"Раздел {fallback_index}"


def _short_section_title(title, max_len=100):
    text = str(title or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def is_requirement_paragraph(text):
    """Длинный нумерованный абзац-требование, а не заголовок кейса."""
    txt = str(text or "").strip()
    if not txt:
        return False
    if len(txt) > _SECTION_HEADER_MAX:
        return True
    if len(txt) > 60 and _REQ_VERB_RE.search(txt):
        return True
    if re.match(r"^\d+[\.\)]\s+", txt) and _REQ_VERB_RE.search(txt):
        return True
    return False


def _first_short_label(text, max_len=40):
    """Короткая подпись после двоеточия (до « - » или запятой)."""
    tail = str(text or "").strip().lstrip(":").strip()
    if not tail:
        return ""
    for sep in (" - ", " – ", " — ", ","):
        if sep in tail:
            head = tail.split(sep, 1)[0].strip()
            if head and len(head) <= max_len and not is_requirement_paragraph(head):
                return head
    if len(tail) <= max_len and not is_requirement_paragraph(tail):
        return tail
    return ""


def shorten_display_title(text, max_len=_SECTION_HEADER_MAX):
    """Сокращает длинный текст до короткой подписи для Name."""
    txt = str(text or "").strip().rstrip(":")
    if not txt:
        return txt
    if len(txt) <= max_len and not is_requirement_paragraph(txt):
        return txt

    header = parse_section_header_line(txt)
    if header:
        return _short_section_title(header, max_len)

    if ":" in txt:
        head = txt.split(":", 1)[0].strip()
        if head and len(head) <= 80 and not is_requirement_paragraph(head):
            tail_label = _first_short_label(txt.split(":", 1)[1])
            if tail_label:
                combined = f"{head}: {tail_label}"
                if len(combined) <= max_len:
                    return combined
            return _short_section_title(head, max_len)

    m = re.match(r"^(.+?)[\.;]", txt)
    if m:
        sentence = m.group(1).strip()
        if sentence and len(sentence) <= max_len and not is_requirement_paragraph(sentence):
            return sentence

    if len(txt) <= max_len:
        return txt
    cut = txt[: max_len - 3].rsplit(" ", 1)[0].rstrip(".,;:")
    return cut + "..."


def infer_table_caption(paragraph_text, table_number=1, section_title=""):
    """Короткое имя table-driven кейса из абзаца перед таблицей."""
    txt = str(paragraph_text or "").strip()
    section = shorten_display_title(section_title) if section_title else ""

    if txt:
        header = parse_section_header_line(txt)
        if header:
            return _short_section_title(header)
        if ":" in txt:
            head = txt.split(":", 1)[0].strip()
            if head and len(head) <= 80 and not is_requirement_paragraph(head):
                tail_label = _first_short_label(txt.split(":", 1)[1])
                if tail_label:
                    return _short_section_title(f"{head}: {tail_label}")
                return _short_section_title(head)
        if len(txt) <= 80 and not is_requirement_paragraph(txt):
            return _short_section_title(txt.rstrip(":"))

    if section and not section.startswith("Раздел "):
        return section
    if section:
        return f"{section} (табл. {table_number})"
    return f"Таблица {table_number}"


def split_into_sections(prose_text):
    text = str(prose_text or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return parts if parts else [text]


def hard_split(text, max_chars):
    """Жёсткая нарезка длинной секции по символам (на границе пробела)."""
    text = str(text or "").strip()
    if not text or len(text) <= max_chars:
        return [text] if text else []

    chunks = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            space = text.rfind(" ", start, end)
            if space > start + max_chars // 2:
                end = space
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        start = end if end > start else start + max_chars
    return chunks
