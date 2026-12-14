"""Очистка текста после извлечения из Word/PDF — убирает бинарный мусор legacy .doc."""
import re
import unicodedata

# Остатки полей Word: { method . getproductofferconfig , version . 2.0 , ... }
_WORD_FIELD_RE = re.compile(
    r"\{\s*(?:method|configid|version|hyperlink|fldinst)\s*\.",
    re.IGNORECASE,
)
_MERGEFORMAT_RE = re.compile(r"\)?\s*\"?\s*\\?\*\s+MERGEFORMAT\s+", re.IGNORECASE)

# Явно бинарный/битый фрагмент: много нечитаемых символов подряд
_GARBAGE_RUN_RE = re.compile(
    r"[\u0080-\u009f\u200b-\u200f\u2028-\u202f\u25a0-\u25ff"
    r"\u3000-\u9fff\ue000-\uf8ff\ufeff\ufffd]{4,}",
)

_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_DIGIT_RE = re.compile(r"\d")
_ALLOWED_PUNCT = set(" .,;:!?()-–—«»\"'%/\\@#&*+=[]{}<>№_|")


def _char_category(ch: str) -> str:
    if not ch:
        return "empty"
    if ch in _ALLOWED_PUNCT or ch.isspace():
        return "punct"
    if _CYRILLIC_RE.match(ch) or _LATIN_RE.match(ch) or _DIGIT_RE.match(ch):
        return "readable"
    code = ord(ch)
    if code == 0xFFFD:
        return "garbage"
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF:
        return "garbage"
    if unicodedata.category(ch) in ("Co", "Cs", "Cn"):
        return "garbage"
    if unicodedata.category(ch).startswith("S") and ch not in _ALLOWED_PUNCT:
        return "garbage"
    return "other"


def _garbage_ratio(text: str) -> float:
    if not text:
        return 0.0
    garbage = 0
    for ch in text:
        cat = _char_category(ch)
        if cat in ("garbage", "other") and not ch.isspace():
            garbage += 1
    return garbage / max(len(text.strip()), 1)


def _truncate_at_garbage_run(line: str) -> str:
    """Обрезает строку, когда начинается длинный «мусорный» фрагмент."""
    if not line:
        return line

    cut_at = len(line)
    i = 0
    while i < len(line):
        if _char_category(line[i]) not in ("garbage", "other"):
            i += 1
            continue
        run_start = i
        run_garbage = 0
        run_len = 0
        while i < len(line) and run_len < 24:
            if _char_category(line[i]) in ("garbage", "other"):
                run_garbage += 1
            run_len += 1
            i += 1

        prev_text = line[:run_start].rstrip()
        tail = line[run_start:].strip()
        tail_without_space = re.sub(r"\s+", "", tail)
        tail_is_mostly_garbage = (
            bool(tail_without_space)
            and sum(
                1
                for ch in tail_without_space
                if _char_category(ch) in ("garbage", "other")
            )
            / len(tail_without_space)
            >= 0.5
        )

        if (
            run_len >= 4
            and run_garbage / run_len >= 0.5
            and (tail_is_mostly_garbage or len(tail_without_space) <= 16)
            and len(prev_text) >= 20
        ):
            cut_at = min(cut_at, run_start)
            break
    if cut_at < len(line):
        return line[:cut_at].rstrip(" ,;.{")
    return line


def _cut_legacy_word_field_tail(line: str) -> str:
    """Обрезает хвост legacy .doc только у полей Word ({ method . ... }), не у обычных {скобок}."""
    m = _WORD_FIELD_RE.search(line)
    if m:
        return line[: m.start()].rstrip(" ,;.{")
    return line


def _clean_line(line: str) -> str:
    line = str(line or "")
    if not line.strip():
        return ""

    line = _cut_legacy_word_field_tail(line)

    line = _WORD_FIELD_RE.sub("", line)
    line = _MERGEFORMAT_RE.sub(" ", line)
    line = _truncate_at_garbage_run(line)
    line = _GARBAGE_RUN_RE.sub(" ", line)
    line = re.sub(r"\s+", " ", line).strip()
    return line


def sanitize_document_text(text: str) -> str:
    """
    Убирает бинарный мусор из legacy .doc (и похожие артефакты).
    Нормальный русский/английский текст сохраняется.
    """
    if not text:
        return ""

    if not isinstance(text, str):
        text = str(text)

    lines_out = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = _clean_line(raw_line)
        if not cleaned:
            continue
        if _garbage_ratio(cleaned) > 0.35:
            continue
        if len(cleaned) < 4 and _garbage_ratio(cleaned) > 0:
            continue
        lines_out.append(cleaned)

    return "\n".join(lines_out)
