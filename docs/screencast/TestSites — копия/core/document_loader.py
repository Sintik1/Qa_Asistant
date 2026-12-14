import inspect
import os

from core.doc_legacy_reader import extract_text_and_tables_from_doc, is_legacy_doc_available
from core.doc_reader import (
    extract_text_and_tables_from_docx as _extract_docx_tables_core,
    extract_text_from_docx as _extract_docx_text_core,
)


def _call_with_optional_clean_text(fn, file_path, clean_text_func=None):
    """Вызывает extractor; clean_text_func — только если функция его принимает."""
    if fn is None:
        raise ValueError("extractor function is not configured")

    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        params = {}

    if "clean_text_func" in params:
        return fn(file_path, clean_text_func=clean_text_func)

    text, meta = fn(file_path)
    cleaner = clean_text_func or (lambda x: x)
    if isinstance(text, str):
        text = cleaner(text)
    return text, meta


SUPPORTED_EXTENSIONS = {".docx", ".doc", ".pdf", ".md", ".markdown", ".txt"}


def get_file_extension(filename):
    return os.path.splitext(filename or "")[1].lower()


def is_supported_document(filename):
    return get_file_extension(filename) in SUPPORTED_EXTENSIONS


def legacy_doc_reader_status():
    """Статус поддержки .doc для healthcheck и диагностики."""
    from core import doc_legacy_reader

    return {
        "available": is_legacy_doc_available(),
        "preferred": "word_com_docx_conversion",
        "word_com_available": doc_legacy_reader._WORD_COM_AVAILABLE,
        "fallback_available": doc_legacy_reader._LEGACY_DOC_AVAILABLE,
        "fallback_package": "sharepoint-to-text",
        "fallback_import_name": "sharepoint2text",
    }


def extract_text_and_tables_from_word(
    file_path,
    clean_text_func=None,
    extract_text_and_tables_from_docx_fn=None,
):
    """Извлечение текста и таблиц из .doc или .docx."""
    ext = get_file_extension(file_path)
    if ext == ".doc":
        return extract_text_and_tables_from_doc(file_path, clean_text_func=clean_text_func)
    if ext == ".docx":
        fn = extract_text_and_tables_from_docx_fn or _extract_docx_tables_core
        return _call_with_optional_clean_text(fn, file_path, clean_text_func=clean_text_func)
    raise ValueError(f"Ожидался Word-файл (.doc/.docx), получен: {ext or 'unknown'}")


def extract_text_from_word_document(
    file_path,
    clean_text_func=None,
    extract_text_from_docx_fn=None,
):
    """Извлечение текста из .doc или .docx."""
    ext = get_file_extension(file_path)
    if ext == ".doc":
        text, _tables_meta = extract_text_and_tables_from_doc(file_path, clean_text_func=clean_text_func)
        return text
    if ext == ".docx":
        fn = extract_text_from_docx_fn or _extract_docx_text_core
        if fn is _extract_docx_text_core:
            return fn(file_path, clean_text_func=clean_text_func)
        try:
            params = inspect.signature(fn).parameters
        except (TypeError, ValueError):
            params = {}
        if "clean_text_func" in params:
            return fn(file_path, clean_text_func=clean_text_func)
        result = fn(file_path)
        cleaner = clean_text_func or (lambda x: x)
        return cleaner(result) if isinstance(result, str) else result
    raise ValueError(f"Ожидался Word-файл (.doc/.docx), получен: {ext or 'unknown'}")


def extract_document_text(
    file_path,
    *,
    extract_text_from_docx=None,
    extract_text_and_tables_from_docx=None,
    clean_text_func=None,
):
    """Извлечение текста из PDF, DOCX, DOC, Markdown или plain text."""
    ext = get_file_extension(file_path)
    cleaner = clean_text_func or (lambda x: x)

    if ext in (".docx", ".doc"):
        text, _meta = extract_text_and_tables_from_word(
            file_path,
            clean_text_func=clean_text_func,
            extract_text_and_tables_from_docx_fn=extract_text_and_tables_from_docx,
        )
        return cleaner(text or ""), ext.lstrip("."), []

    if ext == ".pdf":
        return _extract_pdf_text(file_path, cleaner), "pdf", []

    if ext in (".md", ".markdown", ".txt"):
        return _extract_plain_text(file_path, cleaner), ext.lstrip("."), []

    raise ValueError(
        f"Неподдерживаемый формат файла: {ext or 'unknown'}. "
        f"Допустимо: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
    )


def _extract_plain_text(file_path, cleaner):
    for encoding in ("utf-8", "utf-8-sig", "cp1251", "latin-1"):
        try:
            with open(file_path, "r", encoding=encoding) as f:
                return cleaner(f.read())
        except UnicodeDecodeError:
            continue
    with open(file_path, "rb") as f:
        raw = f.read()
    return cleaner(raw.decode("utf-8", errors="replace"))


def _extract_pdf_text(file_path, cleaner):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "Для чтения PDF установите пакет pypdf: pip install pypdf"
        ) from exc

    reader = PdfReader(file_path)
    parts = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        if page_text.strip():
            parts.append(page_text.strip())
    if not parts:
        raise ValueError("Не удалось извлечь текст из PDF (возможно, скан без OCR).")
    return cleaner("\n\n".join(parts))
