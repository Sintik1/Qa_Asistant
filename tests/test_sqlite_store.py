"""SQLite persistence and local login, without Supabase."""

from __future__ import annotations

import re

from core.models import CreateDocumentCommand
from core.rag_models import IndexDocumentChunkCommand
from infrastructure.sqlite_store import SqliteDatabase, SqliteDocumentChunkRepository, SqliteDocumentRepository


def test_sqlite_document_roundtrip(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "local.db"))
    db = SqliteDatabase(tmp_path / "local.db")
    repo = SqliteDocumentRepository(db)
    created = repo.create(
        CreateDocumentCommand(user_id="user-1", original_filename="req.md", size_bytes=12, mime_type="text/markdown")
    )
    assert repo.get(created.id, "user-1") is not None
    assert repo.get(created.id, "other") is None
    assert repo.list_for_user("user-1")[0].original_filename == "req.md"


def test_sqlite_chunk_match_ranks_closer_vector(tmp_path) -> None:
    db = SqliteDatabase(tmp_path / "rag.db")
    repo = SqliteDocumentChunkRepository(db)
    repo.replace_for_document(
        "doc-1",
        "user-1",
        [
            IndexDocumentChunkCommand(
                user_id="user-1",
                document_id="doc-1",
                chunk_index=0,
                content="far",
                embedding=[0.0, 1.0],
                title="Far",
            ),
            IndexDocumentChunkCommand(
                user_id="user-1",
                document_id="doc-1",
                chunk_index=1,
                content="near",
                embedding=[1.0, 0.0],
                title="Near",
            ),
        ],
    )
    hits = repo.match(user_id="user-1", query_embedding=[1.0, 0.0], match_count=1)
    assert hits[0].content == "near"
    assert hits[0].similarity == 1.0


def test_sqlite_login_skips_supabase(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PERSIST_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "local.db"))
    monkeypatch.setenv("LOCAL_AUTH_EMAIL", "qa@example.com")
    monkeypatch.setenv("LOCAL_AUTH_PASSWORD", "secret-pass")
    monkeypatch.setenv("LOCAL_USER_ID", "11111111-1111-4111-8111-111111111111")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")

    from app import create_app

    app = create_app(testing=True)
    client = app.test_client()

    def _csrf() -> str:
        page = client.get("/login")
        match = re.search(r'name="csrf" value="([^"]+)"', page.get_data(as_text=True))
        assert match is not None
        return match.group(1)

    bad = client.post(
        "/login",
        data={"csrf": _csrf(), "email": "qa@example.com", "password": "wrong"},
    )
    assert bad.status_code == 401
    assert "Неверный email или пароль." in bad.get_data(as_text=True)

    ok = client.post(
        "/login",
        data={"csrf": _csrf(), "email": "qa@example.com", "password": "secret-pass"},
    )
    assert ok.status_code == 302
    assert ok.headers["Location"].endswith("/")

    home = client.get("/")
    assert home.status_code == 200
    assert app.extensions["persist_mode"] == "sqlite"
