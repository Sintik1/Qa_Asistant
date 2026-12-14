"""Тесты очистки бинарного мусора из извлечённого текста."""
import sys

sys.path.insert(0, ".")

from core.text_sanitizer import sanitize_document_text


def test_keeps_normal_russian_text():
    src = "Проверка подключенных услуг в профиле пользователя."
    assert sanitize_document_text(src) == src


def test_truncates_after_word_field_garbage():
    src = (
        "Проверка подключенных услуг в профиле "
        "{ method . getproductofferconfig , version . 2.0 , configid . snoop ,"
        "沪瑶潔僣牡淳≈∠†⋈›"
    )
    out = sanitize_document_text(src)
    assert "подключенных услуг" in out
    assert "getproductofferconfig" not in out
    assert "沪" not in out


def test_keeps_curly_braces_in_normal_text():
    src = "Параметр {apiVersion} и поле {userId} в JSON-ответе."
    assert sanitize_document_text(src) == src


def test_drops_fully_garbage_line():
    src = "Нормальный текст\n沪瑶潔僣牡淳≈∠†⋈›\nЕщё нормальный"
    out = sanitize_document_text(src)
    assert "Нормальный текст" in out
    assert "Ещё нормальный" in out
    assert "沪" not in out


def test_truncates_short_garbage_tail_but_keeps_next_paragraph():
    src = (
        "Переключение всех предложений безусловно \uf0fc\uf0e7\uf0dc\uf0b6\n"
        "Следующий раздел документа должен сохраниться."
    )
    out = sanitize_document_text(src)
    assert "Переключение всех предложений безусловно" in out
    assert "\uf0fc" not in out
    assert "Следующий раздел документа должен сохраниться." in out


if __name__ == "__main__":
    test_keeps_normal_russian_text()
    test_truncates_after_word_field_garbage()
    test_drops_fully_garbage_line()
    print("OK")
