"""Тесты чтения legacy .doc через sharepoint-to-text."""
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, ".")

from core.doc_legacy_reader import (
    _WORD_COM_AVAILABLE,
    extract_text_and_tables_from_doc,
    is_legacy_doc_available,
    _LEGACY_DOC_AVAILABLE,
)


class _FakeTable:
    def __init__(self, rows):
        self._rows = rows

    def get_table(self):
        return self._rows


class _FakeUnit:
    def __init__(self, text="", tables=None):
        self._text = text
        self._tables = tables or []

    def get_text(self):
        return self._text

    def get_tables(self):
        return self._tables


class _FakeDocResult:
    def __init__(self, units, full_text=""):
        self._units = units
        self._full_text = full_text or ""
        self.tables = []

    def iterate_units(self, ignore_images=True):
        yield from self._units

    def iterate_tables(self):
        return iter(())

    def get_full_text(self):
        return self._full_text


def test_legacy_doc_available_when_package_installed():
    assert is_legacy_doc_available() == (_WORD_COM_AVAILABLE or _LEGACY_DOC_AVAILABLE)


@patch("core.doc_legacy_reader.sharepoint2text")
@patch("core.doc_legacy_reader._WORD_COM_AVAILABLE", False)
def test_extract_text_from_doc_mocked(mock_s2t, tmp_path):
    if not _LEGACY_DOC_AVAILABLE:
        return

    doc_path = tmp_path / "sample.doc"
    doc_path.write_bytes(b"fake-doc-content")

    fake_result = _FakeDocResult(
        units=[_FakeUnit(text="Раздел 1\nТребование к системе.")],
        full_text="Раздел 1\nТребование к системе.",
    )
    mock_s2t.read_file.return_value = iter([fake_result])

    text, tables_meta = extract_text_and_tables_from_doc(str(doc_path))

    assert "Требование к системе" in text
    assert tables_meta == []
    mock_s2t.read_file.assert_called_once_with(str(doc_path), ignore_images=True)


@patch("core.doc_legacy_reader.sharepoint2text")
@patch("core.doc_legacy_reader._WORD_COM_AVAILABLE", False)
def test_extract_tables_from_doc_mocked(mock_s2t, tmp_path):
    if not _LEGACY_DOC_AVAILABLE:
        return

    doc_path = tmp_path / "table.doc"
    doc_path.write_bytes(b"fake-doc")

    table = _FakeTable([["Колонка A", "Колонка B"], ["1", "2"]])
    fake_result = _FakeDocResult(
        units=[_FakeUnit(text="Таблица настроек", tables=[table])],
    )
    mock_s2t.read_file.return_value = iter([fake_result])

    text, tables_meta = extract_text_and_tables_from_doc(str(doc_path))

    assert "TABLE_1_START" in text
    assert len(tables_meta) == 1
    assert tables_meta[0]["headers"] == ["Колонка A", "Колонка B"]


@patch("core.doc_legacy_reader._LEGACY_DOC_AVAILABLE", False)
@patch("core.doc_legacy_reader._WORD_COM_AVAILABLE", False)
def test_missing_package_raises_clear_error(tmp_path):
    doc_path = tmp_path / "x.doc"
    doc_path.write_bytes(b"x")
    try:
        extract_text_and_tables_from_doc(str(doc_path))
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "pywin32" in str(exc)
        assert "sharepoint-to-text" in str(exc)
        assert "requirements.txt" in str(exc)


@patch("core.doc_legacy_reader._WORD_COM_AVAILABLE", True)
@patch("core.doc_legacy_reader._extract_doc_via_converted_docx")
def test_doc_prefers_converted_docx_reader(mock_convert_reader, tmp_path):
    doc_path = tmp_path / "converted.doc"
    doc_path.write_bytes(b"fake-doc")
    mock_convert_reader.return_value = ("Текст из DOCX reader", [{"table_number": 1}])

    text, tables_meta = extract_text_and_tables_from_doc(str(doc_path))

    assert text == "Текст из DOCX reader"
    assert tables_meta == [{"table_number": 1}]
    mock_convert_reader.assert_called_once_with(str(doc_path), clean_text_func=None)


if __name__ == "__main__":
    import tempfile
    from pathlib import Path

    test_legacy_doc_available_when_package_installed()
    with tempfile.TemporaryDirectory() as tmp:
        test_missing_package_raises_clear_error(Path(tmp))
    print("OK — для полного набора: python -m pytest tests/test_doc_legacy_reader.py -q")
