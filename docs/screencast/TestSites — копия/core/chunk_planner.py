"""Планирование чанков для больших документов требований."""
import hashlib
import re
from dataclasses import dataclass, field

from core import chunk_config
from core.text_sections import (
    extract_section_header_from_block,
    hard_split,
    infer_section_title,
    split_into_sections,
)


@dataclass
class ChunkItem:
    index: int
    title: str
    text: str
    char_count: int = 0
    section_id: str = ""
    section_title: str = ""
    part_index: int = 1
    parts_total: int = 1

    def __post_init__(self):
        self.char_count = len(self.text or "")
        if not self.section_title:
            self.section_title = self.title
        if not self.section_id:
            self.section_id = f"section_{self.index + 1}"


@dataclass
class ChunkPlan:
    mode: str
    prose_chars: int
    chunks: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    truncated: bool = False

    @property
    def chunks_total(self):
        return len(self.chunks)


def resolve_mode(prose_chars):
    if prose_chars <= 0:
        return "single"
    if prose_chars <= chunk_config.SINGLE_MAX:
        return "single"
    if prose_chars <= chunk_config.CHUNKED_MAX:
        return "chunked"
    if prose_chars <= chunk_config.HARD_MAX:
        return "chunked_strict"
    return "blocked"


def build_chunk_plan(prose_text):
    """Строит план: single | chunked | chunked_strict | blocked."""
    prose = str(prose_text or "").strip()
    prose_chars = len(prose)
    mode = resolve_mode(prose_chars)

    if not chunk_config.chunking_enabled():
        mode = "single"

    plan = ChunkPlan(mode=mode, prose_chars=prose_chars)

    if mode == "blocked":
        plan.warnings.append(
            f"Документ слишком большой ({prose_chars} симв. прозы). "
            f"Лимит {chunk_config.HARD_MAX}. Разбейте ТЗ на части."
        )
        return plan

    if mode == "single":
        if prose:
            plan.chunks = [
                ChunkItem(index=0, title=infer_section_title(prose, 1), text=prose)
            ]
        return plan

    sections = split_into_sections(prose)
    if chunk_config.section_first_chunking_enabled():
        plan.chunks = _build_section_first_chunks(sections, prose)
        _dedupe_chunks(plan)
        _apply_cap(plan)
        return plan

    raw_chunks = []
    target = chunk_config.CHUNK_TARGET_CHARS
    min_chars = chunk_config.CHUNK_MIN_CHARS
    buffer = []
    buffer_len = 0
    buffer_title = None
    current_section = infer_section_title(prose, 1)

    def flush_buffer():
        nonlocal buffer, buffer_len, buffer_title
        if not buffer:
            return
        raw_chunks.append(
            {"title": buffer_title or current_section, "text": "\n\n".join(buffer)}
        )
        buffer = []
        buffer_len = 0
        buffer_title = None

    for section in sections:
        header = extract_section_header_from_block(section)
        if header:
            current_section = header

        if len(section) > target:
            flush_buffer()
            for piece in hard_split(section, target):
                raw_chunks.append({"title": current_section, "text": piece})
            continue
        if buffer_len + len(section) > target and buffer:
            flush_buffer()
        if not buffer:
            buffer_title = current_section
        buffer.append(section)
        buffer_len += len(section)
    flush_buffer()

    merged = []
    for piece in raw_chunks:
        if merged and len(piece["text"]) < min_chars:
            merged[-1] = {
                "title": merged[-1]["title"],
                "text": f"{merged[-1]['text']}\n\n{piece['text']}",
            }
        else:
            merged.append(piece)

    plan.chunks = [
        ChunkItem(
            index=i,
            title=piece["title"],
            text=piece["text"],
            section_id=f"section_{i + 1}",
            section_title=piece["title"],
        )
        for i, piece in enumerate(merged)
    ]
    _dedupe_chunks(plan)
    _apply_cap(plan)
    return plan


def _chunk_fingerprint(text):
    normalized = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _dedupe_chunks(plan):
    """Удаляет полностью одинаковые чанки до отправки в ИИ."""
    if not plan.chunks:
        return

    seen = {}
    unique = []
    removed = []
    for chunk in plan.chunks:
        fp = _chunk_fingerprint(chunk.text)
        if fp in seen:
            removed.append((chunk.index + 1, seen[fp] + 1))
            continue
        seen[fp] = len(unique)
        unique.append(chunk)

    if not removed:
        return

    for idx, chunk in enumerate(unique):
        chunk.index = idx
        chunk.char_count = len(chunk.text or "")

    plan.chunks = unique
    details = ", ".join(f"{dup}->{orig}" for dup, orig in removed[:10])
    if len(removed) > 10:
        details += f", ещё {len(removed) - 10}"
    plan.warnings.append(
        "Удалены дублирующиеся чанки до отправки в ИИ "
        f"({len(removed)} шт.; дубль->оригинал: {details})."
    )


def _section_id(index, title):
    base = str(title or f"section_{index}").strip().lower()
    safe = []
    for ch in base:
        if ch.isalnum():
            safe.append(ch)
        elif safe and safe[-1] != "_":
            safe.append("_")
    slug = "".join(safe).strip("_")[:60] or f"section_{index}"
    return f"s{index}_{slug}"


_TESTABLE_TEXT_RE = re.compile(
    r"\b(реализовать|настроить|добавить|изменить|отображать|отображается|"
    r"передавать|передает|передаёт|должен|должна|должно|должны|"
    r"недоступн|доступн|запрещ|создать|сохран|провер|рассроч|оплат)\b",
    re.IGNORECASE,
)
_GENERIC_SECTION_RE = re.compile(r"^Раздел\s+\d+$", re.IGNORECASE)

_BOILERPLATE_TITLE_RE = re.compile(
    r"^(?:версия\s*\d*|оглавление|содержание|список\s+(?:таблиц|рисунков)|"
    r"термины|определения|история\s+изменений|согласование|"
    r"прохождение\s+документа|основные\s+термины)$",
    re.IGNORECASE,
)


def _is_header_only_or_boilerplate(text, title):
    """Не отправляем в ИИ оглавление/служебные заголовки без требований."""
    compact = re.sub(r"\s+", " ", str(text or "")).strip()
    title_compact = re.sub(r"\s+", " ", str(title or "")).strip()
    if not compact:
        return True
    if len(compact) <= 120:
        if _BOILERPLATE_TITLE_RE.match(compact) or _BOILERPLATE_TITLE_RE.match(title_compact):
            return True
        if compact.lower().strip(":") == title_compact.lower().strip(":"):
            return True
        if not _TESTABLE_TEXT_RE.search(compact):
            return True
    return False


def _build_section_first_chunks(sections, prose):
    """Строит чанки по границам заголовков, группируя абзацы внутри раздела."""
    chunks = []
    current_section = infer_section_title(prose, 1)
    target = chunk_config.CHUNK_TARGET_CHARS
    soft_max = max(chunk_config.CHUNK_SECTION_SOFT_MAX, target)
    buffer = []
    buffer_len = 0
    buffer_title = current_section
    buffer_section_idx = 1

    def emit_buffer():
        nonlocal buffer, buffer_len, buffer_title, buffer_section_idx
        if not buffer:
            return
        text = "\n\n".join(buffer).strip()
        if len(buffer) == 1 and _is_header_only_or_boilerplate(text, buffer_title):
            buffer = []
            buffer_len = 0
            return
        sec_id = _section_id(buffer_section_idx, buffer_title)
        should_hard_split = len(text) > soft_max or (
            len(text) > target and _GENERIC_SECTION_RE.match(str(buffer_title or ""))
        )
        if not should_hard_split:
            chunks.append(
                ChunkItem(
                    index=len(chunks),
                    title=buffer_title,
                    text=text,
                    section_id=sec_id,
                    section_title=buffer_title,
                )
            )
        else:
            pieces = hard_split(text, target)
            total = len(pieces)
            for part_idx, piece in enumerate(pieces, start=1):
                part_title = buffer_title if total == 1 else f"{buffer_title} (часть {part_idx}/{total})"
                chunks.append(
                    ChunkItem(
                        index=len(chunks),
                        title=part_title,
                        text=piece,
                        section_id=sec_id,
                        section_title=buffer_title,
                        part_index=part_idx,
                        parts_total=total,
                    )
                )
        buffer = []
        buffer_len = 0

    for section_idx, section in enumerate(sections, start=1):
        header = extract_section_header_from_block(section)
        if header:
            emit_buffer()
            current_section = header
            buffer_title = header
            buffer_section_idx = section_idx
        elif not buffer:
            buffer_title = current_section or infer_section_title(section, section_idx)
            buffer_section_idx = section_idx

        section_len = len(section)
        if buffer and buffer_len + section_len > soft_max:
            emit_buffer()
            buffer_title = current_section or infer_section_title(section, section_idx)
            buffer_section_idx = section_idx

        buffer.append(section)
        buffer_len += section_len

    emit_buffer()

    return chunks


def _apply_cap(plan):
    planned = len(plan.chunks)
    cap = chunk_config.CHUNK_MAX_COUNT_CAP
    if planned > cap:
        plan.truncated = True
        plan.warnings.append(
            f"Документ разбит на {planned} частей, но CHUNK_MAX_COUNT_CAP={cap}; "
            f"обработаны только первые {cap}, хвост документа не отправлен в ИИ. "
            "Чтобы уменьшить число чанков без потери хвоста, увеличьте CHUNK_TARGET_CHARS "
            "или CHUNK_SECTION_SOFT_MAX, а не уменьшайте CHUNK_MAX_COUNT_CAP."
        )
        plan.chunks = plan.chunks[:cap]
