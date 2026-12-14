"""Тесты планировщика чанков."""
import sys

sys.path.insert(0, ".")

from core import chunk_config
from core.chunk_planner import build_chunk_plan
from core.text_sections import extract_prose_from_requirements, strip_table_blocks


def test_small_document_single_mode():
    text = "Абзац один.\n\nАбзац два."
    plan = build_chunk_plan(text)
    assert plan.mode == "single"
    assert len(plan.chunks) == 1


def test_medium_document_chunked(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(chunk_config, "SINGLE_MAX", 1000)
    monkeypatch.setattr(chunk_config, "CHUNK_TARGET_CHARS", 800)
    monkeypatch.setattr(chunk_config, "CHUNK_MIN_CHARS", 0)
    monkeypatch.setattr(chunk_config, "section_first_chunking_enabled", lambda: False)
    prose = ("Раздел A.\n\n" + "Требование номер. " * 120).strip()
    plan = build_chunk_plan(prose)
    assert plan.mode == "chunked"
    assert len(plan.chunks) >= 2
    assert all(c.char_count <= 900 for c in plan.chunks)


def test_strip_table_blocks():
    raw = (
        "Введение в систему.\n\n"
        "TABLE_BLOCK_BEGIN_1\n"
        "TABLE_1_START ; TABLE_1_COLUMNS: A || B\n"
        "TABLE_BLOCK_END_1\n\n"
        "Заключение."
    )
    prose = extract_prose_from_requirements(raw)
    assert "TABLE_BLOCK" not in prose
    assert "Введение" in prose
    assert "Заключение" in prose


def test_chunking_disabled_forces_single(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunking_enabled", lambda: False)
    monkeypatch.setattr(chunk_config, "SINGLE_MAX", 100)
    long_text = "x" * 5000
    plan = build_chunk_plan(long_text)
    assert plan.mode == "single"


def test_chunk_plan_carries_section_title(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(chunk_config, "SINGLE_MAX", 500)
    monkeypatch.setattr(chunk_config, "CHUNK_TARGET_CHARS", 300)
    monkeypatch.setattr(chunk_config, "CHUNK_MIN_CHARS", 0)
    monkeypatch.setattr(chunk_config, "CHUNK_SECTION_SOFT_MAX", 300)
    prose = (
        "3. Основные требования\n\n"
        "1. " + "Длинное требование с текстом. " * 30 + "\n\n"
        "2. " + "Ещё одно длинное требование. " * 30
    )
    plan = build_chunk_plan(prose)
    assert plan.mode == "chunked"
    assert plan.chunks
    for chunk in plan.chunks:
        assert chunk.section_title == "3. Основные требования"
        assert chunk.section_id
        assert "Длинное требование" not in chunk.title


def test_section_first_does_not_mix_sections(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(chunk_config, "SINGLE_MAX", 100)
    monkeypatch.setattr(chunk_config, "CHUNK_TARGET_CHARS", 1000)
    monkeypatch.setattr(chunk_config, "CHUNK_SECTION_SOFT_MAX", 2000)
    monkeypatch.setattr(chunk_config, "section_first_chunking_enabled", lambda: True)
    prose = (
        "1. Первый раздел\n\n"
        + "Требование первого раздела. " * 8
        + "\n\n2. Второй раздел\n\n"
        + "Требование второго раздела. " * 8
    )
    plan = build_chunk_plan(prose)
    titles = [c.section_title for c in plan.chunks]
    assert "1. Первый раздел" in titles
    assert "2. Второй раздел" in titles


def test_section_first_skips_toc_headers_before_cap(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(chunk_config, "SINGLE_MAX", 50)
    monkeypatch.setattr(chunk_config, "CHUNK_TARGET_CHARS", 300)
    monkeypatch.setattr(chunk_config, "CHUNK_SECTION_SOFT_MAX", 600)
    monkeypatch.setattr(chunk_config, "CHUNK_MAX_COUNT_CAP", 3)
    monkeypatch.setattr(chunk_config, "section_first_chunking_enabled", lambda: True)
    prose = (
        "Версия 7\n\n"
        "Оглавление\n\n"
        "1. Основные требования\n\n"
        "Реализовать в CRM новую Акцию. "
        "Повторное участие в Акции не допускается. "
        "Доставка Оборудования с Опцией курьером недоступна.\n\n"
        "2. BIS\n\n"
        "Настроить ТП рассрочки и единовременной продажи."
    )
    plan = build_chunk_plan(prose)
    assert plan.chunks
    assert all(c.title not in ("Версия 7", "Оглавление") for c in plan.chunks)
    assert any("Основные требования" in c.section_title for c in plan.chunks)


def test_duplicate_chunks_are_removed_before_processing(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(chunk_config, "SINGLE_MAX", 50)
    monkeypatch.setattr(chunk_config, "CHUNK_TARGET_CHARS", 1000)
    monkeypatch.setattr(chunk_config, "CHUNK_SECTION_SOFT_MAX", 2000)
    monkeypatch.setattr(chunk_config, "section_first_chunking_enabled", lambda: True)
    duplicate = (
        "1. Связанные документы\n\n"
        "Проверить, что ссылка на первую реализацию акции указана правильно.\n\n"
        "Проверить, что ссылка на последнюю задачу указана правильно."
    )
    prose = f"{duplicate}\n\n{duplicate}\n\n2. Продажа\n\nПроверить продажу только через CRM."

    plan = build_chunk_plan(prose)

    texts = [c.text for c in plan.chunks]
    assert len(texts) == len(set(texts))
    assert any("Удалены дублирующиеся чанки" in w for w in plan.warnings)


def test_generic_large_section_split_by_target(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(chunk_config, "SINGLE_MAX", 100)
    monkeypatch.setattr(chunk_config, "CHUNK_TARGET_CHARS", 500)
    monkeypatch.setattr(chunk_config, "CHUNK_SECTION_SOFT_MAX", 25000)
    monkeypatch.setattr(chunk_config, "section_first_chunking_enabled", lambda: True)
    prose = " ".join(
        f"Требование без явных заголовков номер {idx} должно проверяться системой."
        for idx in range(120)
    )

    plan = build_chunk_plan(prose)

    assert plan.mode == "chunked"
    assert plan.chunks_total > 1
    assert all(c.char_count <= 650 for c in plan.chunks)


if __name__ == "__main__":
    test_small_document_single_mode()
    test_strip_table_blocks()
    print("OK")
