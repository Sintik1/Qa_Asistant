"""Чтение legacy .doc (Word 97–2003).

Основной путь на Windows: конвертируем .doc во временный .docx через Microsoft Word
и читаем тем же reader-ом, что и обычный .docx. Это сохраняет таблицы лучше,
чем прямой текстовый extractor legacy .doc.

Fallback: sharepoint-to-text (import sharepoint2text).
"""
import os
import re
import shutil
import tempfile
from pathlib import Path

from core.doc_reader import (
    _normalize_table_row_cells,
    extract_text_and_tables_from_docx,
    format_table_from_rows,
)
from core.text_sections import infer_table_caption, parse_section_header_line, _short_section_title

try:
    import pythoncom
    import win32com.client

    _WORD_COM_AVAILABLE = True
except ImportError:
    pythoncom = None
    win32com = None
    _WORD_COM_AVAILABLE = False

try:
    import sharepoint2text

    _LEGACY_DOC_AVAILABLE = True
except ImportError:
    sharepoint2text = None
    _LEGACY_DOC_AVAILABLE = False

_LEGACY_DOC_INSTALL_HINT = (
    "Для чтения .doc установите зависимости проекта: pip install -r requirements.txt. "
    "Рекомендуемый путь на Windows: Microsoft Word + pywin32; fallback: sharepoint-to-text."
)


def is_legacy_doc_available():
    """True, если есть основной DOC->DOCX reader или fallback для .doc."""
    return _WORD_COM_AVAILABLE or _LEGACY_DOC_AVAILABLE


def _convert_doc_to_docx_with_word(file_path):
    """Конвертирует .doc во временный .docx через Microsoft Word COM."""
    if not _WORD_COM_AVAILABLE:
        raise RuntimeError("pywin32 недоступен, DOC->DOCX конвертация через Word невозможна.")

    temp_dir = tempfile.mkdtemp(prefix="legacy_docx_")
    docx_path = os.path.join(temp_dir, f"{Path(file_path).stem}.docx")

    word = None
    document = None
    pythoncom.CoInitialize()
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        document = word.Documents.Open(
            os.path.abspath(file_path),
            ConfirmConversions=False,
            ReadOnly=True,
            AddToRecentFiles=False,
        )
        # 16 = wdFormatXMLDocument (.docx)
        document.SaveAs2(os.path.abspath(docx_path), FileFormat=16)
        return docx_path, temp_dir
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    finally:
        if document is not None:
            try:
                document.Close(False)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()


def _extract_doc_via_converted_docx(file_path, clean_text_func=None):
    """Читает .doc тем же кодом, что и .docx, через временную конвертацию."""
    docx_path, temp_dir = _convert_doc_to_docx_with_word(file_path)
    try:
        return extract_text_and_tables_from_docx(docx_path, clean_text_func=clean_text_func)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def extract_text_and_tables_from_doc(file_path, clean_text_func=None):
    """Извлечение текста и таблиц из legacy .doc."""
    if _WORD_COM_AVAILABLE:
        try:
            return _extract_doc_via_converted_docx(file_path, clean_text_func=clean_text_func)
        except Exception as exc:
            print(f"Предупреждение: DOC->DOCX конвертация через Word не удалась, fallback на sharepoint2text: {exc}")

    if not _LEGACY_DOC_AVAILABLE:
        raise RuntimeError(_LEGACY_DOC_INSTALL_HINT)

    result = next(sharepoint2text.read_file(file_path, ignore_images=True))

    sections = []
    current_lines = []
    tables_meta = []
    table_number = 0
    last_paragraph_text = ""
    current_section_title = ""

    def is_section_header(text):
        txt = (text or "").strip()
        if not txt:
            return False
        if parse_section_header_line(txt):
            return True
        return len(txt) <= 120 and txt.isupper()

    def flush_section():
        nonlocal current_lines
        if current_lines:
            sections.append("\n".join(current_lines))
            current_lines = []

    def append_table_rows(rows):
        nonlocal table_number, last_paragraph_text, current_section_title
        normalized_rows = []
        for row in rows:
            cells = _normalize_table_row_cells(row)
            if any(c != "-" for c in cells):
                normalized_rows.append(cells)
        if not normalized_rows:
            return

        table_number += 1
        title = infer_table_caption(
            last_paragraph_text,
            table_number=table_number,
            section_title=current_section_title,
        )
        table_text, meta = format_table_from_rows(
            normalized_rows,
            table_number=table_number,
            table_title=title,
        )
        if table_text:
            current_lines.append(f"TABLE_BLOCK_BEGIN_{table_number}")
            current_lines.append(table_text)
            current_lines.append(f"TABLE_BLOCK_END_{table_number}")
        if meta:
            meta["section_title"] = current_section_title
            tables_meta.append(meta)

    for unit in result.iterate_units(ignore_images=True):
        unit_text = (unit.get_text() or "").strip()
        if unit_text:
            for line in unit_text.splitlines():
                line = line.strip()
                if not line:
                    continue
                if is_section_header(line) and current_lines:
                    flush_section()
                if is_section_header(line):
                    header = parse_section_header_line(line)
                    current_section_title = header or _short_section_title(line)
                current_lines.append(line)
                last_paragraph_text = line

        try:
            unit_tables = list(unit.get_tables())
        except Exception as exc:
            print(f"Предупреждение: не удалось прочитать таблицы unit из .doc: {exc}")
            unit_tables = []
        for table_data in unit_tables:
            try:
                append_table_rows(table_data.get_table())
            except Exception as exc:
                print(f"Предупреждение: пропущена проблемная таблица .doc: {exc}")

    if not tables_meta:
        try:
            fallback_tables = list(result.iterate_tables())
        except Exception as exc:
            print(f"Предупреждение: не удалось прочитать fallback-таблицы .doc: {exc}")
            fallback_tables = []
        for table_iface in fallback_tables:
            try:
                append_table_rows(table_iface.get_table())
            except Exception as exc:
                print(f"Предупреждение: пропущена проблемная fallback-таблица .doc: {exc}")

    if current_lines:
        sections.append("\n".join(current_lines))

    if not sections:
        full_text = (result.get_full_text() or "").strip()
        if full_text:
            sections.append(full_text)

    if not sections and not tables_meta:
        raise ValueError("Не удалось извлечь текст из .doc (файл пуст или формат не поддерживается).")

    section_marker = "<<<SECTION_BREAK>>>"
    combined_text = f"\n{section_marker}\n".join(sections) if sections else ""

    cleaner = clean_text_func or (lambda x: x)
    combined_text = cleaner(combined_text)
    combined_text = combined_text.replace(section_marker, "\n\n")
    return combined_text, tables_meta
