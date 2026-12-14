"""Replace prompt markers with the parsed requirements or template text."""

from __future__ import annotations

import re

REQUIREMENTS_PLACEHOLDERS: tuple[str, ...] = (
    "*Тут текст требований*",
    "*Тут вставить текст требований*",
    "*Тут вставить текстовый формат документа*",
    "*Тут вставить документ*",
    "<ТУТ БУДЕТ ВСТАВЛЕН ТЕКСТ ДОКУМЕНТА>",
    "<ТУТ БУДЕТ ВСТАВЛЕН ТЕКСТ ТРЕБОВАНИЙ>",
)

TEMPLATE_PLACEHOLDERS: tuple[str, ...] = (
    "*Тут вставить шаблон*",
    "*Вставить шаблон*",
    "*Тут текст шаблонов*",
    "*Тут вставить шаблоны*",
    "*Тут вставить шаблоны сценариев*",
    "*Тут вставить шаблон сценариев*",
)


def fill_prompt_placeholders(
    prompt: str | None,
    *,
    requirements_text: str | None = None,
    template_text: str | None = None,
) -> str | None:
    """Substitute known markers. A prompt without those markers is returned as-is."""
    if prompt is None:
        return None
    filled = prompt
    requirements = (requirements_text or "").strip()
    template = (template_text or "").strip()
    if requirements:
        filled = _replace_markers(filled, REQUIREMENTS_PLACEHOLDERS, requirements)
    if template:
        filled = _replace_markers(filled, TEMPLATE_PLACEHOLDERS, template)
    return filled


def insert_requirements_text(prompt: str | None, extracted: str | None) -> str:
    """Put a requirements file into the prompt as soon as the user picks it."""
    return _insert_extracted(prompt, extracted, REQUIREMENTS_PLACEHOLDERS)


def insert_template_text(prompt: str | None, extracted: str | None) -> str:
    """Add a template without dropping the prompt that is already there."""
    return _insert_extracted(prompt, extracted, TEMPLATE_PLACEHOLDERS, at_end=True)


def _insert_extracted(
    prompt: str | None,
    extracted: str | None,
    markers: tuple[str, ...],
    *,
    at_end: bool = False,
) -> str:
    text = (extracted or "").strip()
    source = prompt or ""
    if not text:
        return source
    if not source.strip():
        return text
    # Longer markers first, so «*Вставить шаблон*» does not eat «*Тут вставить шаблон*».
    for marker in sorted(markers, key=len, reverse=True):
        pattern = re.compile(re.escape(marker), flags=re.IGNORECASE)
        if pattern.search(source):
            return pattern.sub(lambda _match, replacement=text: replacement, source, count=1)
    if at_end:
        separator = "\n" if source.endswith("\n\n") else "\n\n"
        return f"{source}{separator}{text}"
    gap = source.find("\n\n")
    if gap != -1:
        position = gap + 2
    else:
        line = source.find("\n")
        position = len(source) if line == -1 else line + 1
    before, after = source[:position], source[position:]
    if after.strip():
        return f"{before}\n\n{text}\n\n{after}"
    return f"{before}\n\n{text}"


def _replace_markers(text: str, markers: tuple[str, ...], value: str) -> str:
    for marker in markers:
        pattern = re.compile(re.escape(marker), flags=re.IGNORECASE)
        text = pattern.sub(lambda _match, replacement=value: replacement, text)
    return text
