"""SQLite repositories for a machine that cannot reach Supabase.

The file keeps documents, runs, cases, libraries, and RAG chunks.
Search is cosine similarity in this process. Leopold stays the chat model.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import threading
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.errors import AppError
from core.models import (
    CaseRow,
    CreateDocumentCommand,
    CreateRunCommand,
    Document,
    GenerationRun,
    LibraryItem,
    UpdateTestCaseCommand,
    UserSettings,
)
from core.rag_models import (
    CaseChunkRecord,
    DocumentChunkRecord,
    IndexCaseChunkCommand,
    IndexDocumentChunkCommand,
)
from infrastructure.rag_memory_store import _cosine

_SCHEMA = """
CREATE TABLE IF NOT EXISTS local_users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL DEFAULT '',
    password_salt TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY,
    display_name TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    mime_type TEXT,
    size_bytes INTEGER NOT NULL,
    storage_path TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS generation_runs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    status TEXT NOT NULL,
    chunk_size INTEGER NOT NULL,
    chunk_overlap INTEGER NOT NULL,
    chunk_method TEXT NOT NULL,
    error_message TEXT,
    case_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS generation_chunks (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    content_preview TEXT,
    storage_path TEXT,
    status TEXT,
    retry_count INTEGER,
    raw_response_path TEXT,
    error_message TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS test_cases (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    step TEXT NOT NULL,
    expected_result TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    chunk_id TEXT
);
CREATE TABLE IF NOT EXISTS user_settings (
    user_id TEXT PRIMARY KEY,
    chunk_size INTEGER NOT NULL,
    chunk_overlap INTEGER NOT NULL,
    chunk_method TEXT NOT NULL,
    has_api_token INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS user_prompts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS scenario_templates (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS document_chunks (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    section_number TEXT,
    section_path TEXT,
    title TEXT,
    content TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    embedding TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS case_chunks (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    source_type TEXT NOT NULL,
    test_case_id TEXT,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    step TEXT NOT NULL,
    expected_result TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',
    content TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    embedding TEXT NOT NULL DEFAULT '[]'
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_sqlite_path() -> Path:
    raw = (os.getenv("SQLITE_PATH") or "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    root = Path(__file__).resolve().parents[1]
    return root / "data" / "local.db"


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _loads(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt_bytes = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 200_000)
    return salt_bytes.hex(), digest.hex()


def verify_password(password: str, salt_hex: str, hash_hex: str) -> bool:
    if not salt_hex or not hash_hex:
        return False
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    _, digest = hash_password(password, salt)
    return hmac.compare_digest(digest, hash_hex)


class SqliteDatabase:
    """One connection. Writes commit under a lock so Flask threads do not interleave."""

    def __init__(self, path: Path | str) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params))

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        with self._lock:
            self._conn.execute(sql, params)
            self._conn.commit()

    def transaction(self, statements: Sequence[tuple[str, Sequence[Any]]]) -> None:
        with self._lock:
            try:
                for sql, params in statements:
                    self._conn.execute(sql, params)
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise


def ensure_local_user(db: SqliteDatabase) -> None:
    """Set the local password from env without calling Supabase."""
    email = (os.getenv("LOCAL_AUTH_EMAIL") or "").strip().lower()
    password = os.getenv("LOCAL_AUTH_PASSWORD") or ""
    if not email or not password:
        return
    salt, digest = hash_password(password)
    rows = db.query("SELECT id FROM local_users WHERE email = ?", (email,))
    if rows:
        db.execute(
            "UPDATE local_users SET password_hash = ?, password_salt = ? WHERE email = ?",
            (digest, salt, email),
        )
        return
    user_id = (os.getenv("LOCAL_USER_ID") or "").strip() or str(uuid.uuid4())
    db.transaction(
        [
            (
                "INSERT INTO local_users (id, email, password_hash, password_salt) VALUES (?, ?, ?, ?)",
                (user_id, email, digest, salt),
            ),
            (
                "INSERT OR IGNORE INTO profiles (id, display_name, created_at) VALUES (?, ?, ?)",
                (user_id, email, _now()),
            ),
        ]
    )


def login_local(email: str, password: str) -> tuple[str, str]:
    """Return ``(local token, email)`` checked against the SQLite file."""
    mail = email.strip().lower()
    db = SqliteDatabase(default_sqlite_path())
    ensure_local_user(db)
    rows = db.query(
        "SELECT id, password_hash, password_salt FROM local_users WHERE email = ?",
        (mail,),
    )
    if not rows or not verify_password(password, rows[0]["password_salt"], rows[0]["password_hash"]):
        raise AppError(code="UNAUTHORIZED", status_code=401, message="Неверный email или пароль.")
    return f"local:{rows[0]['id']}", mail


class SqliteDocumentRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def create(self, cmd: CreateDocumentCommand) -> Document:
        doc_id = str(uuid.uuid4())
        path = cmd.storage_path or f"documents/{cmd.user_id}/{doc_id}/{cmd.original_filename}"
        created = _now()
        self._db.execute(
            """
            INSERT INTO documents (
                id, user_id, original_filename, mime_type, size_bytes, storage_path, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'uploaded', ?)
            """,
            (doc_id, cmd.user_id, cmd.original_filename, cmd.mime_type, cmd.size_bytes, path, created),
        )
        return Document(
            id=doc_id,
            user_id=cmd.user_id,
            original_filename=cmd.original_filename,
            mime_type=cmd.mime_type,
            size_bytes=cmd.size_bytes,
            storage_path=path,
            status="uploaded",
            created_at=created,
        )

    def get(self, document_id: str, user_id: str) -> Document | None:
        rows = self._db.query(
            "SELECT * FROM documents WHERE id = ? AND user_id = ?",
            (document_id, user_id),
        )
        return _document(rows[0]) if rows else None

    def list_for_user(self, user_id: str) -> list[Document]:
        rows = self._db.query(
            "SELECT * FROM documents WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        )
        return [_document(row) for row in rows]

    def save(self, document: Document) -> Document:
        current = self.get(document.id, document.user_id)
        if current is None:
            raise KeyError(document.id)
        self._db.execute(
            """
            UPDATE documents
            SET original_filename = ?, mime_type = ?, size_bytes = ?, storage_path = ?, status = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                document.original_filename,
                document.mime_type,
                document.size_bytes,
                document.storage_path,
                document.status,
                document.id,
                document.user_id,
            ),
        )
        return document


class SqliteRunRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def create(self, cmd: CreateRunCommand) -> GenerationRun:
        run_id = str(uuid.uuid4())
        created = _now()
        self._db.execute(
            """
            INSERT INTO generation_runs (
                id, user_id, document_id, status, chunk_size, chunk_overlap, chunk_method,
                error_message, case_count, created_at
            ) VALUES (?, ?, ?, 'pending', ?, ?, ?, NULL, 0, ?)
            """,
            (
                run_id,
                cmd.user_id,
                cmd.document_id,
                cmd.chunk_size,
                cmd.chunk_overlap,
                cmd.chunk_method,
                created,
            ),
        )
        return GenerationRun(
            id=run_id,
            user_id=cmd.user_id,
            document_id=cmd.document_id,
            status="pending",
            chunk_size=cmd.chunk_size,
            chunk_overlap=cmd.chunk_overlap,
            chunk_method=cmd.chunk_method,
            created_at=created,
        )

    def get(self, run_id: str, user_id: str) -> GenerationRun | None:
        rows = self._db.query(
            "SELECT * FROM generation_runs WHERE id = ? AND user_id = ?",
            (run_id, user_id),
        )
        return _run(rows[0]) if rows else None

    def list_for_user(self, user_id: str) -> list[GenerationRun]:
        rows = self._db.query(
            "SELECT * FROM generation_runs WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        )
        return [_run(row) for row in rows]

    def delete(self, run_id: str, user_id: str) -> bool:
        if self.get(run_id, user_id) is None:
            return False
        self._db.transaction(
            [
                ("DELETE FROM test_cases WHERE run_id = ? AND user_id = ?", (run_id, user_id)),
                ("DELETE FROM generation_runs WHERE id = ? AND user_id = ?", (run_id, user_id)),
            ]
        )
        return True

    def save(self, run: GenerationRun) -> GenerationRun:
        self._db.execute(
            """
            UPDATE generation_runs
            SET status = ?, error_message = ?, case_count = ?, chunk_size = ?,
                chunk_overlap = ?, chunk_method = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                run.status,
                run.error_message,
                run.case_count,
                run.chunk_size,
                run.chunk_overlap,
                run.chunk_method,
                run.id,
                run.user_id,
            ),
        )
        return run


class SqliteTestCaseRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def get(self, case_id: str, user_id: str) -> CaseRow | None:
        rows = self._db.query(
            "SELECT * FROM test_cases WHERE id = ? AND user_id = ?",
            (case_id, user_id),
        )
        return _case(rows[0]) if rows else None

    def list_for_run(self, run_id: str, user_id: str) -> list[CaseRow]:
        rows = self._db.query(
            "SELECT * FROM test_cases WHERE run_id = ? AND user_id = ? ORDER BY sort_order",
            (run_id, user_id),
        )
        return [_case(row) for row in rows]

    def replace_for_run(self, run_id: str, user_id: str, cases: list[CaseRow]) -> list[CaseRow]:
        statements: list[tuple[str, Sequence[Any]]] = [
            ("DELETE FROM test_cases WHERE run_id = ? AND user_id = ?", (run_id, user_id))
        ]
        for case in cases:
            statements.append(
                (
                    """
                    INSERT INTO test_cases (
                        id, run_id, user_id, name, status, step, expected_result, sort_order, chunk_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        case.id,
                        run_id,
                        user_id,
                        case.name,
                        case.status,
                        case.step,
                        case.expected_result,
                        case.sort_order,
                        case.chunk_id,
                    ),
                )
            )
        self._db.transaction(statements)
        return self.list_for_run(run_id, user_id)

    def update(self, case_id: str, user_id: str, cmd: UpdateTestCaseCommand) -> CaseRow | None:
        case = self.get(case_id, user_id)
        if case is None:
            return None
        if cmd.name is not None:
            case.name = cmd.name
        if cmd.status is not None:
            case.status = cmd.status
        if cmd.step is not None:
            case.step = cmd.step
        if cmd.expected_result is not None:
            case.expected_result = cmd.expected_result
        if cmd.sort_order is not None:
            case.sort_order = cmd.sort_order
        self._db.execute(
            """
            UPDATE test_cases
            SET name = ?, status = ?, step = ?, expected_result = ?, sort_order = ?
            WHERE id = ? AND user_id = ?
            """,
            (case.name, case.status, case.step, case.expected_result, case.sort_order, case_id, user_id),
        )
        return case


class SqliteSettingsRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def get_or_create(self, user_id: str) -> UserSettings:
        rows = self._db.query("SELECT * FROM user_settings WHERE user_id = ?", (user_id,))
        if rows:
            return _settings(rows[0])
        self._db.execute(
            """
            INSERT INTO user_settings (user_id, chunk_size, chunk_overlap, chunk_method, has_api_token)
            VALUES (?, 4000, 200, 'header', 0)
            """,
            (user_id,),
        )
        return UserSettings(user_id=user_id)

    def update(self, user_id: str, patch: dict) -> UserSettings:
        current = self.get_or_create(user_id)
        allowed = {"chunk_size", "chunk_overlap", "chunk_method", "has_api_token"}
        for key, value in patch.items():
            if key in allowed:
                setattr(current, key, value)
        self._db.execute(
            """
            UPDATE user_settings
            SET chunk_size = ?, chunk_overlap = ?, chunk_method = ?, has_api_token = ?
            WHERE user_id = ?
            """,
            (
                current.chunk_size,
                current.chunk_overlap,
                current.chunk_method,
                1 if current.has_api_token else 0,
                user_id,
            ),
        )
        return current


class SqliteLibraryRepository:
    def __init__(self, db: SqliteDatabase, table: str) -> None:
        if table not in {"user_prompts", "scenario_templates"}:
            raise ValueError(table)
        self._db = db
        self._table = table

    def list_for_user(self, user_id: str) -> list[LibraryItem]:
        rows = self._db.query(
            f"SELECT * FROM {self._table} WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        )
        return [_library(row) for row in rows]

    def get(self, item_id: str, user_id: str) -> LibraryItem | None:
        rows = self._db.query(
            f"SELECT * FROM {self._table} WHERE id = ? AND user_id = ?",
            (item_id, user_id),
        )
        return _library(rows[0]) if rows else None

    def create(self, user_id: str, name: str, content: str) -> LibraryItem:
        stamp = _now()
        item_id = str(uuid.uuid4())
        self._db.execute(
            f"""
            INSERT INTO {self._table} (id, user_id, name, content, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (item_id, user_id, name, content, stamp, stamp),
        )
        return LibraryItem(
            id=item_id,
            user_id=user_id,
            name=name,
            content=content,
            created_at=stamp,
            updated_at=stamp,
        )

    def update(
        self,
        item_id: str,
        user_id: str,
        *,
        name: str | None,
        content: str | None,
    ) -> LibraryItem | None:
        item = self.get(item_id, user_id)
        if item is None:
            return None
        if name is not None:
            item.name = name
        if content is not None:
            item.content = content
        item.updated_at = _now()
        self._db.execute(
            f"UPDATE {self._table} SET name = ?, content = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (item.name, item.content, item.updated_at, item_id, user_id),
        )
        return item

    def delete(self, item_id: str, user_id: str) -> bool:
        if self.get(item_id, user_id) is None:
            return False
        self._db.execute(
            f"DELETE FROM {self._table} WHERE id = ? AND user_id = ?",
            (item_id, user_id),
        )
        return True


class SqliteDocumentChunkRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def replace_for_document(
        self,
        document_id: str,
        user_id: str,
        chunks: Sequence[IndexDocumentChunkCommand],
    ) -> int:
        statements: list[tuple[str, Sequence[Any]]] = [
            (
                "DELETE FROM document_chunks WHERE document_id = ? AND user_id = ?",
                (document_id, user_id),
            )
        ]
        for cmd in chunks:
            statements.append(
                (
                    """
                    INSERT INTO document_chunks (
                        id, user_id, document_id, chunk_index, section_number, section_path,
                        title, content, metadata, embedding
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        cmd.user_id,
                        cmd.document_id,
                        cmd.chunk_index,
                        cmd.section_number,
                        cmd.section_path,
                        cmd.title,
                        cmd.content,
                        _dumps(dict(cmd.metadata)),
                        _dumps(list(cmd.embedding)),
                    ),
                )
            )
        self._db.transaction(statements)
        return len(chunks)

    def match(
        self,
        *,
        user_id: str,
        query_embedding: Sequence[float],
        match_count: int = 5,
        exclude_document_id: str | None = None,
        only_document_id: str | None = None,
    ) -> list[DocumentChunkRecord]:
        rows = self._db.query("SELECT * FROM document_chunks WHERE user_id = ?", (user_id,))
        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            if exclude_document_id and row["document_id"] == exclude_document_id:
                continue
            if only_document_id and row["document_id"] != only_document_id:
                continue
            scored.append((_cosine(query_embedding, _loads(row["embedding"], [])), row))
        scored.sort(key=lambda item: item[0], reverse=True)
        out: list[DocumentChunkRecord] = []
        for sim, row in scored[: max(match_count, 1)]:
            out.append(
                DocumentChunkRecord(
                    id=row["id"],
                    user_id=row["user_id"],
                    document_id=row["document_id"],
                    chunk_index=row["chunk_index"],
                    content=row["content"],
                    section_number=row["section_number"],
                    section_path=row["section_path"],
                    title=row["title"],
                    metadata=dict(_loads(row["metadata"], {})),
                    similarity=sim,
                )
            )
        return out


class SqliteCaseChunkRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def upsert_many(self, chunks: Sequence[IndexCaseChunkCommand]) -> int:
        statements: list[tuple[str, Sequence[Any]]] = []
        for cmd in chunks:
            row_id = cmd.test_case_id or str(uuid.uuid4())
            statements.append(
                ("DELETE FROM case_chunks WHERE id = ? AND user_id = ?", (row_id, cmd.user_id))
            )
            statements.append(
                (
                    """
                    INSERT INTO case_chunks (
                        id, user_id, source_type, test_case_id, name, status, step,
                        expected_result, tags, content, metadata, embedding
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row_id,
                        cmd.user_id,
                        cmd.source_type,
                        cmd.test_case_id,
                        cmd.name,
                        cmd.status,
                        cmd.step,
                        cmd.expected_result,
                        _dumps(list(cmd.tags)),
                        cmd.content,
                        _dumps(dict(cmd.metadata)),
                        _dumps(list(cmd.embedding)),
                    ),
                )
            )
        self._db.transaction(statements)
        return len(chunks)

    def match(
        self,
        *,
        user_id: str,
        query_embedding: Sequence[float],
        match_count: int = 5,
        source_types: Sequence[str] | None = None,
    ) -> list[CaseChunkRecord]:
        allowed = set(source_types or ["template", "approved_case"])
        rows = self._db.query("SELECT * FROM case_chunks WHERE user_id = ?", (user_id,))
        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            if row["source_type"] not in allowed:
                continue
            scored.append((_cosine(query_embedding, _loads(row["embedding"], [])), row))
        scored.sort(key=lambda item: item[0], reverse=True)
        out: list[CaseChunkRecord] = []
        for sim, row in scored[: max(match_count, 1)]:
            tags = _loads(row["tags"], [])
            out.append(
                CaseChunkRecord(
                    id=row["id"],
                    user_id=row["user_id"],
                    source_type=row["source_type"],
                    name=row["name"],
                    content=row["content"],
                    status=row["status"],
                    step=row["step"],
                    expected_result=row["expected_result"],
                    tags=tuple(tags),
                    test_case_id=row["test_case_id"],
                    metadata=dict(_loads(row["metadata"], {})),
                    similarity=sim,
                )
            )
        return out


def open_sqlite_repositories(
    path: Path | None = None,
) -> tuple[object, object, object, object, object, object, object, object, str]:
    db = SqliteDatabase(path or default_sqlite_path())
    ensure_local_user(db)
    return (
        SqliteDocumentRepository(db),
        SqliteRunRepository(db),
        SqliteTestCaseRepository(db),
        SqliteSettingsRepository(db),
        SqliteDocumentChunkRepository(db),
        SqliteCaseChunkRepository(db),
        SqliteLibraryRepository(db, "user_prompts"),
        SqliteLibraryRepository(db, "scenario_templates"),
        "sqlite",
    )


def _document(row: sqlite3.Row) -> Document:
    return Document(
        id=row["id"],
        user_id=row["user_id"],
        original_filename=row["original_filename"],
        mime_type=row["mime_type"],
        size_bytes=int(row["size_bytes"]),
        storage_path=row["storage_path"],
        status=row["status"],
        created_at=row["created_at"],
    )


def _run(row: sqlite3.Row) -> GenerationRun:
    return GenerationRun(
        id=row["id"],
        user_id=row["user_id"],
        document_id=row["document_id"],
        status=row["status"],
        chunk_size=int(row["chunk_size"]),
        chunk_overlap=int(row["chunk_overlap"]),
        chunk_method=row["chunk_method"],
        error_message=row["error_message"],
        case_count=int(row["case_count"] or 0),
        created_at=row["created_at"],
    )


def _case(row: sqlite3.Row) -> CaseRow:
    return CaseRow(
        id=row["id"],
        run_id=row["run_id"],
        user_id=row["user_id"],
        name=row["name"],
        status=row["status"],
        step=row["step"],
        expected_result=row["expected_result"],
        sort_order=int(row["sort_order"] or 0),
        chunk_id=row["chunk_id"],
    )


def _settings(row: sqlite3.Row) -> UserSettings:
    return UserSettings(
        user_id=row["user_id"],
        chunk_size=int(row["chunk_size"]),
        chunk_overlap=int(row["chunk_overlap"]),
        chunk_method=row["chunk_method"],
        has_api_token=bool(row["has_api_token"]),
    )


def _library(row: sqlite3.Row) -> LibraryItem:
    return LibraryItem(
        id=row["id"],
        user_id=row["user_id"],
        name=row["name"],
        content=row["content"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
