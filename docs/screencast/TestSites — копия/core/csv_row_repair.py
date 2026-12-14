"""Восстановление смещённых колонок CSV после парсинга ответа Leopold."""
import re

_VALID_STATUSES = {
    "approved",
    "draft",
    "error",
    "deprecated",
    "new",
    "blocked",
    "ready",
    "obsolete",
}

_STEP_START_WORDS = (
    "проверить",
    "открыть",
    "нажать",
    "ввести",
    "убедиться",
    "запустить",
    "выбрать",
    "создать",
    "отправить",
    "выполнить",
    "удостовериться",
)

# Второе предложение в Step часто = Expected (Zephyr ломается на ."", ...)
_EXPECTED_SENTENCE_START = re.compile(
    r"^(?:Кнопка|Чек-бокс|Запрос|Уведомление|Поле|Диалог|Метод|Функция|ТТ\b|CRM\b|"
    r"Заявка|АСРЗ|OSB|Оператор|Нотификация|Таблица|График|Маршрут)",
    re.IGNORECASE,
)

_STEP_MERGED_EXPECTED_RE = re.compile(
    r"^(?P<step>.+?[.!?])"
    r'(?:\s*\.?""|\s*",)\s*'
    r"(?P<expected>.+)$",
    re.DOTALL,
)


def normalize_csv_field_value(value: str) -> str:
    """
    Нормализует текст поля перед экспортом в CSV.
    Leopold часто отдаёт \\«...\\" — приводим к обычным кавычкам для csv.writer.
    """
    text = str(value or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r'\\"', '"', text)
    text = re.sub(r"\\([А-Яа-яA-Za-z«»])", r"\1", text)
    text = text.replace('.""', ".")
    text = re.sub(r'"\s*""', '"', text)
    return text.strip()


def is_valid_status(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return True
    low = text.lower()
    if low in _VALID_STATUSES:
        return True
    if low.startswith("approved") and len(text) <= 24:
        return True
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9 _-]{0,20}", text):
        return True
    return False


def looks_like_step_start(value: str) -> bool:
    low = str(value or "").strip().lower()
    return any(low.startswith(word) for word in _STEP_START_WORDS)


def _strip_leading_approved_from_step(step: str) -> tuple[str, str | None]:
    text = str(step or "").strip()
    match = re.match(r"^(Approved|Draft|Error)\s*,\s*(.+)$", text, flags=re.IGNORECASE)
    if match:
        return match.group(2).strip(), match.group(1).capitalize()
    return text, None


_STEP_CONTINUATION_PREFIXES = (
    "что ",
    "что,",
    "при ",
    "если ",
    "когда ",
    "ли ",
)


def _repair_leopold_empty_status_split(cells: list) -> list | None:
    """
    Leopold часто отдаёт: Name,,Проверить, что шаг...,Expected с запятыми
    Стандартный csv.reader режет каждую запятую — Expected «размазывается» по колонкам.
    """
    if len(cells) < 5 or cells[1] != "":
        return None
    if cells[2].strip().lower() != "проверить":
        return None

    step_parts = [cells[2], cells[3]]
    idx = 4
    while idx < len(cells) - 1:
        part = cells[idx].strip()
        if part.lower().startswith(_STEP_CONTINUATION_PREFIXES):
            step_parts.append(cells[idx])
            idx += 1
        else:
            break

    step = re.sub(r",\s+", ", ", ", ".join(p.strip() for p in step_parts if p.strip()))
    expected = ", ".join(c.strip() for c in cells[idx:] if c.strip())
    return [cells[0], "Approved", step, expected]


def _looks_like_orphan_expected_fragment(expected: str, step: str) -> bool:
    """Обрывок вроде «кроме Wink ТВ Онлайн.» при полном Step — мусор после смещения."""
    exp = str(expected or "").strip()
    if not exp or len(exp) > 80:
        return False
    if exp.lower() in str(step or "").lower():
        return True
    return bool(re.match(r"^(?:кроме|заявка|этап|окно)\b", exp, re.IGNORECASE))


def _repair_step_merged_expected(cells: list) -> list:
    """
    Чинит Step, куда попало второе предложение через ."", или \", .
    Пример: ...Wink ТВ Онлайн."", Кнопка ... → Step + Expected.
    """
    if len(cells) < 4:
        return cells

    step = normalize_csv_field_value(cells[2])
    expected = normalize_csv_field_value(cells[3])

    match = _STEP_MERGED_EXPECTED_RE.match(step)
    if match:
        first = match.group("step").strip()
        second = match.group("expected").strip()
        if _EXPECTED_SENTENCE_START.match(second):
            cells[2] = first
            if _looks_like_orphan_expected_fragment(expected, first):
                cells[3] = second
            elif expected:
                cells[3] = f"{second} {expected}".strip()
            else:
                cells[3] = second
            return cells

    # «Проверить ... Online., Кнопка ...» без кавычек
    period_comma = re.search(
        r"^(?P<step>.+?[.!?])\s*,\s*(?P<expected>(?:Кнопка|Чек-бокс|Запрос|Уведомление).+)$",
        step,
        re.IGNORECASE | re.DOTALL,
    )
    if period_comma:
        cells[2] = period_comma.group("step").strip()
        second = period_comma.group("expected").strip()
        if _looks_like_orphan_expected_fragment(expected, cells[2]):
            cells[3] = second
        elif expected:
            cells[3] = f"{second} {expected}".strip()
        else:
            cells[3] = second

    return cells


def _repair_step_expected_continuation(cells: list) -> list:
    """
    Step обрезан на запятой: «Проверить, что ... оборудования» + Expected «кроме ... Wink..., Кнопка...».
    """
    if len(cells) < 4:
        return cells

    step = str(cells[2] or "").strip()
    expected = str(cells[3] or "").strip()
    if not step or not expected or not looks_like_step_start(step):
        return cells

    if _EXPECTED_SENTENCE_START.match(expected):
        return cells

    exp = expected.lstrip()
    continues_step = bool(
        re.match(r"^(?:кроме|и |а также|ли |для |на |в |с )", exp, re.IGNORECASE)
        or (exp and exp[0].islower() and not exp.lower().startswith("проверить"))
    )
    if not continues_step:
        return cells

    combined = f"{step.rstrip('.,; ')}, {exp}"
    cells[2] = combined
    cells[3] = ""
    return _repair_step_merged_expected(cells)


def repair_csv_row(row: list) -> list:
    """
    Чинит строки Leopold/CSV:
    - запятая в Name без кавычек сдвигает колонки;
    - пустой Status (,,) теряется и «Проверить» попадает в Status.
    """
    if not row:
        return row

    cells = [str(c or "").strip() for c in row]

    if len(cells) >= 4 and not is_valid_status(cells[1]) and looks_like_step_start(cells[1]):
        cells = [cells[0], "Approved", *cells[1:]]

    while len(cells) >= 3 and not is_valid_status(cells[1]):
        if len(cells) >= 4 and looks_like_step_start(cells[1]):
            break
        cells = [f"{cells[0]}, {cells[1]}".strip(" ,")] + cells[2:]

    if len(cells) >= 3:
        fixed_step, leaked_status = _strip_leading_approved_from_step(cells[2])
        if leaked_status:
            cells[1] = leaked_status
            cells[2] = fixed_step

    leopold_fixed = _repair_leopold_empty_status_split(cells)
    if leopold_fixed:
        cells = leopold_fixed

    if len(cells) >= 4:
        cells = _repair_step_expected_continuation(cells)
        cells = _repair_step_merged_expected(cells)
        cells[2] = normalize_csv_field_value(cells[2])
        cells[3] = normalize_csv_field_value(cells[3])
        if '.""' in cells[2] or '."",' in cells[2]:
            cells = _repair_step_merged_expected(cells)

    return cells
