"""Тесты DOCX reader: мусор в одном абзаце не должен обрезать документ дальше."""
import sys

import docx

sys.path.insert(0, ".")

from core.doc_reader import extract_text_from_docx, format_table_from_rows
from core.text_sanitizer import sanitize_document_text


def test_docx_garbage_tail_keeps_following_paragraph(tmp_path):
    path = tmp_path / "garbage_tail.docx"
    document = docx.Document()
    document.add_paragraph("Первый абзац требований.")
    document.add_paragraph("Переключение всех предложений безусловно \uf0fc\uf0e7\uf0dc\uf0b6")
    document.add_paragraph("Следующий раздел документа должен сохраниться.")
    document.save(path)

    text = extract_text_from_docx(str(path), clean_text_func=sanitize_document_text)

    assert "Первый абзац требований." in text
    assert "Переключение всех предложений безусловно" in text
    assert "\uf0fc" not in text
    assert "Следующий раздел документа должен сохраниться." in text


def test_table_garbage_tail_keeps_following_rows():
    table_text, _meta = format_table_from_rows(
        [
            ["Тип оплаты", "Условие"],
            ["Единовременная настройка \uf0fc\uf0e7\uf0dc\uf0b6", "Проблемная строка"],
            ["Рассрочка 2 года", "Строка после проблемной ячейки"],
        ],
        table_number=1,
        table_title="Таблица настроек",
    )

    cleaned = sanitize_document_text(table_text)

    assert "Единовременная настройка" in cleaned
    assert "\uf0fc" not in cleaned
    assert "Рассрочка 2 года" in cleaned
    assert "Строка после проблемной ячейки" in cleaned
