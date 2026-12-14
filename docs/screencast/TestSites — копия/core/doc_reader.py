import re

import docx

from core.text_sections import infer_table_caption, parse_section_header_line, _short_section_title
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph


def iter_block_items(doc):
    """Итерация по элементам документа в исходном порядке: Paragraph/Table."""
    parent = doc.element.body
    for child in parent.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


def _normalize_table_row_cells(cells):
    normalized = []
    for cell in cells:
        cell_text = str(cell or "").replace("\n", " ").replace("\r", " ")
        cell_text = " ".join(cell_text.split()).strip()
        normalized.append(cell_text if cell_text else "-")
    return normalized


def format_table_from_rows(normalized_rows, table_number=1, table_title=""):
    """Форматирование строк таблицы в структурированный текст для ИИ + мета."""
    if not normalized_rows:
        return "", None

    headers = normalized_rows[0]
    data_rows = normalized_rows[1:] if len(normalized_rows) > 1 else []

    parts = []
    parts.append(f"TABLE_{table_number}_START")
    if table_title:
        parts.append(f"TABLE_{table_number}_TITLE: {table_title}")
    parts.append(f"TABLE_{table_number}_COLUMNS: " + " || ".join(headers))

    if data_rows:
        for idx, row_cells in enumerate(data_rows, start=1):
            parts.append(f"TABLE_{table_number}_ROW_{idx}: " + " || ".join(row_cells))
    else:
        parts.append(f"TABLE_{table_number}_ROW_1: " + " || ".join(headers))

    # Важно: каждая строка таблицы отдельной строкой текста.
    # Для legacy .doc в одной ячейке может быть битый хвост; если вся таблица
    # склеена в одну строку, санитайзер обрезает все последующие строки таблицы.
    table_text = "\n".join(parts)

    first_col_values = []
    if data_rows and len(data_rows[0]) > 0:
        for r in data_rows:
            if r and len(r) > 0 and r[0] and r[0] != "-":
                first_col_values.append(r[0])
    first_col_values = list(dict.fromkeys(first_col_values))[:200]

    meta = {
        "table_number": table_number,
        "title": table_title or f"Таблица {table_number}",
        "headers": headers,
        "first_col_values": first_col_values,
        "rows_count": len(data_rows) if data_rows else 0,
        "data_rows": data_rows[:200] if data_rows else [],
    }
    return table_text, meta


def extract_table_text(table, table_number=1, table_title=""):
    """Извлечение таблицы в структурированном формате для ИИ + мета для склейки результата."""
    try:
        normalized_rows = []
        for row in table.rows:
            cells = _normalize_table_row_cells(cell.text for cell in row.cells)
            if any(c != "-" for c in cells):
                normalized_rows.append(cells)
        return format_table_from_rows(normalized_rows, table_number=table_number, table_title=table_title)
    except Exception as e:
        print(f"Ошибка при извлечении таблицы: {e}")
        import traceback

        traceback.print_exc()
        return "", None


def extract_text_and_tables_from_docx(file_path, clean_text_func=None):
    """Извлечение текста + метаданных таблиц из DOCX в исходном порядке."""
    doc = docx.Document(file_path)
    tables_meta = []

    sections = []
    current_lines = []

    last_paragraph_text = ""
    current_section_title = ""
    table_number = 0

    def is_section_header(paragraph: Paragraph) -> bool:
        txt = (paragraph.text or "").strip()
        if not txt:
            return False
        try:
            style_name = (paragraph.style.name or "").lower()
        except Exception:
            style_name = ""
        if style_name.startswith("heading"):
            return True
        return parse_section_header_line(txt) is not None

    for block in iter_block_items(doc):
        if isinstance(block, Paragraph):
            text = (block.text or "").strip()
            if not text:
                continue

            if is_section_header(block) and current_lines:
                sections.append("\n".join(current_lines))
                current_lines = []

            if is_section_header(block):
                header = parse_section_header_line(text)
                if header:
                    current_section_title = header
                else:
                    try:
                        style_name = (block.style.name or "").lower()
                    except Exception:
                        style_name = ""
                    if style_name.startswith("heading"):
                        current_section_title = _short_section_title(text)

            current_lines.append(text)
            last_paragraph_text = text

        elif isinstance(block, Table):
            table_number += 1
            title = infer_table_caption(
                last_paragraph_text,
                table_number=table_number,
                section_title=current_section_title,
            )
            table_text, meta = extract_table_text(block, table_number=table_number, table_title=title)
            if table_text:
                current_lines.append(f"TABLE_BLOCK_BEGIN_{table_number}")
                current_lines.append(table_text)
                current_lines.append(f"TABLE_BLOCK_END_{table_number}")
            if meta:
                meta["section_title"] = current_section_title
                tables_meta.append(meta)

    if current_lines:
        sections.append("\n".join(current_lines))

    section_marker = "<<<SECTION_BREAK>>>"
    combined_text = f"\n{section_marker}\n".join(sections) if sections else ""

    cleaner = clean_text_func or (lambda x: x)
    combined_text = cleaner(combined_text)
    combined_text = combined_text.replace(section_marker, "\n\n")
    return combined_text, tables_meta


def extract_text_from_docx(file_path, clean_text_func=None):
    """Извлечение текста из DOCX файла, включая таблицы и их содержимое."""
    try:
        combined_text, _tables_meta = extract_text_and_tables_from_docx(file_path, clean_text_func=clean_text_func)
        cleaner = clean_text_func or (lambda x: x)
        cleaned_text = cleaner(combined_text)
        return cleaned_text
    except Exception as e:
        return f"Ошибка при чтении файла: {str(e)}"
