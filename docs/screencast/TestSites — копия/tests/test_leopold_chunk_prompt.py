"""Тесты выбора system_prompt для чанков Leopold."""
import sys

sys.path.insert(0, ".")

from core import chunk_config
from integrations.leopold_client import (
    CHUNK_SYSTEM_PROMPT,
    DEFAULT_SYSTEM_PROMPT,
    select_sampling_params,
    select_system_prompt,
)


def test_select_system_prompt_chunk_strict_enabled(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunk_strict_system_prompt_enabled", lambda: True)
    prompt, mode = select_system_prompt(chunk_mode=True)
    assert prompt == CHUNK_SYSTEM_PROMPT
    assert mode == "chunk_strict"


def test_select_system_prompt_chunk_disabled_rollback(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunk_strict_system_prompt_enabled", lambda: False)
    prompt, mode = select_system_prompt(chunk_mode=True)
    assert prompt == DEFAULT_SYSTEM_PROMPT
    assert mode == "default"


def test_select_system_prompt_single_unchanged(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunk_strict_system_prompt_enabled", lambda: True)
    prompt, mode = select_system_prompt(chunk_mode=False)
    assert prompt == DEFAULT_SYSTEM_PROMPT
    assert mode == "default"


def test_select_sampling_params_chunk_lower_temperature(monkeypatch):
    monkeypatch.setattr(chunk_config, "chunk_strict_system_prompt_enabled", lambda: True)
    monkeypatch.setattr(chunk_config, "chunk_request_temperature", lambda: 0.0)
    params = select_sampling_params(chunk_mode=True)
    assert params["temperature"] == 0.0
    assert params["top_p"] == 0.85
