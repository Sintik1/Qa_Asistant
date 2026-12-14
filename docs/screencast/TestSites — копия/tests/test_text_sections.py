"""Тесты определения заголовков разделов."""
import sys

sys.path.insert(0, ".")

from core.text_sections import (
    clean_prompt_artifacts_from_body,
    extract_section_header_from_block,
    infer_section_title,
    infer_table_caption,
    is_requirement_paragraph,
    parse_section_header_line,
    shorten_display_title,
    split_prompt_shell_and_body,
)


def test_long_numbered_requirement_is_not_section_header():
    long_req = (
        "1. В таблицу со сведениями по открытым ТТ добавить информацию "
        "по маршруту и типу документа из нетипизированных сообщений"
    )
    assert parse_section_header_line(long_req) is None
    assert is_requirement_paragraph(long_req)


def test_short_numbered_section_header():
    assert parse_section_header_line("3. Основные требования") == "3. Основные требования"


def test_split_prompt_shell_and_body():
    prompt = "Инструкция для модели.\n\n" + ("Требование. " * 50)
    shell, body = split_prompt_shell_and_body(prompt)
    assert shell == "Инструкция для модели."
    assert body.startswith("Требование.")


def test_split_prompt_shell_without_break():
    prompt = "Один длинный блок без пустой строки"
    shell, body = split_prompt_shell_and_body(prompt)
    assert shell == ""
    assert body == prompt


def test_split_prompt_shell_keeps_tail_instructions_after_requirements():
    prompt = (
        "Ты Senior QA.\n\n"
        "Текст требований\n\n"
        "C-113109 МСК оборудование.\n\n"
        "Основные требования Реализовать акцию.\n\n"
        "Основные задачи:\n"
        "Создание функциональных тест-кейсов.\n\n"
        "Обязательные правила:\n"
        "Строго по документу."
    )
    shell, body = split_prompt_shell_and_body(prompt)
    assert "Ты Senior QA" in shell
    assert "Основные задачи" in shell
    assert "Обязательные правила" in shell
    assert "C-113109" in body
    assert "Основные задачи" not in body


def test_split_prompt_shell_inline_requirements_marker():
    prompt = (
        "Ты Senior QA. ТЕкст требований Основные требования Реализовать акцию. "
        "Основные задачи: Создать тест-кейсы. Обязательные правила: строго."
    )
    shell, body = split_prompt_shell_and_body(prompt)
    assert "Ты Senior QA" in shell
    assert "Основные задачи" in shell
    assert "Обязательные правила" in shell
    assert body == "Основные требования Реализовать акцию"


def test_clean_prompt_artifacts_from_body_removes_instruction_tail():
    text = (
        "Основные требования Реализовать акцию. "
        "Основные задачи: Создать функциональные тест-кейсы. "
        "Формат выходных данных: CSV."
    )
    cleaned = clean_prompt_artifacts_from_body(text)
    assert cleaned == "Основные требования Реализовать акцию"


def test_infer_section_title_skips_requirement_paragraph():
    long_req = (
        "1. В таблицу со сведениями по открытым ТТ добавить информацию "
        "по маршруту и типу документа из нетипизированных сообщений"
    )
    assert infer_section_title(f"{long_req}\n\nЕщё текст", 2) == "Раздел 2"


def test_extract_section_header_from_block():
    block = "3. Основные требования\n\n1. Длинное требование с глаголом добавить что-то"
    assert extract_section_header_from_block(block) == "3. Основные требования"


def test_infer_table_caption_from_colon_label():
    para = "Создание заявки на ТО: Обязательные поля и возможность сохранить заявку"
    assert infer_table_caption(para, table_number=3) == "Создание заявки на ТО"


def test_infer_table_caption_long_requirement_uses_section():
    long_req = (
        "1) новое поле маршрут (route) и занятое окно в графике - изменить "
        "действующий маршрут прохождения Клиентского ТТ в АСРЗ"
    )
    assert infer_table_caption(long_req, table_number=5, section_title="Правила маршрутизации") == (
        "Правила маршрутизации"
    )


def test_shorten_display_title():
    long_name = (
        "3. При клике на гиперссылку «Назначен», должна быть возможность "
        "перейти в таблицу для просмотра истории изменения/переносов в графике"
    )
    short = shorten_display_title(long_name)
    assert len(short) <= 100
    assert "гиперссылку" not in short or len(short) < len(long_name)


if __name__ == "__main__":
    test_long_numbered_requirement_is_not_section_header()
    test_short_numbered_section_header()
    test_infer_section_title_skips_requirement_paragraph()
    test_extract_section_header_from_block()
    test_infer_table_caption_from_colon_label()
    test_infer_table_caption_long_requirement_uses_section()
    test_shorten_display_title()
    print("OK")
