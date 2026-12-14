"""Тесты загрузки Leopold-конфига из .env."""
import importlib
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _reload_config(monkeypatch, env_path):
    import integrations.leopold_config as lc

    importlib.reload(lc)
    monkeypatch.setattr(lc, "_ENV_PATH", str(env_path))
    lc._FILE_CACHE = {"mtime": None, "values": {}, "encoding": None}
    return lc


def test_reads_token_from_utf8_env(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "LEOPOLD_API_URL=https://example.test/chat\nLEOPOLD_TOKEN=secret-from-file\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("LEOPOLD_TOKEN", raising=False)
    monkeypatch.delenv("LEOPOLD_API_URL", raising=False)
    lc = _reload_config(monkeypatch, env_path)
    assert lc.get_leopold_token() == "secret-from-file"
    assert lc.get_leopold_api_url() == "https://example.test/chat"


def test_reads_token_from_utf16_env(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    content = "LEOPOLD_TOKEN=utf16-token\nLEOPOLD_API_URL=https://utf16.test\n"
    env_path.write_bytes(content.encode("utf-16-le"))
    monkeypatch.delenv("LEOPOLD_TOKEN", raising=False)
    monkeypatch.delenv("LEOPOLD_API_URL", raising=False)
    lc = _reload_config(monkeypatch, env_path)
    assert lc.get_leopold_token() == "utf16-token"
    assert lc.get_leopold_api_url() == "https://utf16.test"


def test_file_overrides_stale_process_env(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("LEOPOLD_TOKEN=good-token\n", encoding="utf-8")
    monkeypatch.setenv("LEOPOLD_TOKEN", "stale-wrong-token")
    lc = _reload_config(monkeypatch, env_path)
    assert lc.get_leopold_token() == "good-token"


def test_strips_quotes_in_env_file(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text('LEOPOLD_TOKEN="quoted-token"\n', encoding="utf-8")
    monkeypatch.delenv("LEOPOLD_TOKEN", raising=False)
    lc = _reload_config(monkeypatch, env_path)
    assert lc.get_leopold_token() == "quoted-token"
