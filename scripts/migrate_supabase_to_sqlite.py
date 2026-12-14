"""Copy Supabase public rows into the local SQLite file.

Usage from the repository root:

    .venv/bin/python scripts/migrate_supabase_to_sqlite.py

Passwords are not copied. On the other machine set LOCAL_AUTH_EMAIL
to an exported address and LOCAL_AUTH_PASSWORD to a new password.
The file is data/local.db (or SQLITE_PATH). It is not committed.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from infrastructure.sqlite_store import SqliteDatabase, default_sqlite_path  # noqa: E402

TABLES = (
    "profiles",
    "user_settings",
    "documents",
    "generation_runs",
    "generation_chunks",
    "test_cases",
    "user_prompts",
    "scenario_templates",
    "document_chunks",
    "case_chunks",
)

_INSERTS: dict[str, str] = {
    "profiles": "INSERT OR REPLACE INTO profiles (id, display_name, created_at) VALUES (?, ?, ?)",
    "user_settings": """
        INSERT OR REPLACE INTO user_settings
        (user_id, chunk_size, chunk_overlap, chunk_method, has_api_token)
        VALUES (?, ?, ?, ?, ?)
    """,
    "documents": """
        INSERT OR REPLACE INTO documents
        (id, user_id, original_filename, mime_type, size_bytes, storage_path, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """,
    "generation_runs": """
        INSERT OR REPLACE INTO generation_runs
        (id, user_id, document_id, status, chunk_size, chunk_overlap, chunk_method,
         error_message, case_count, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
    "generation_chunks": """
        INSERT OR REPLACE INTO generation_chunks
        (id, run_id, user_id, chunk_index, content_preview, storage_path, status,
         retry_count, raw_response_path, error_message, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
    "test_cases": """
        INSERT OR REPLACE INTO test_cases
        (id, run_id, user_id, name, status, step, expected_result, sort_order, chunk_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
    "user_prompts": """
        INSERT OR REPLACE INTO user_prompts
        (id, user_id, name, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)
    """,
    "scenario_templates": """
        INSERT OR REPLACE INTO scenario_templates
        (id, user_id, name, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)
    """,
    "document_chunks": """
        INSERT OR REPLACE INTO document_chunks
        (id, user_id, document_id, chunk_index, section_number, section_path, title,
         content, metadata, embedding)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
    "case_chunks": """
        INSERT OR REPLACE INTO case_chunks
        (id, user_id, source_type, test_case_id, name, status, step, expected_result,
         tags, content, metadata, embedding)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
}


def _json_text(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("[") or text.startswith("{"):
            return text
        return json.dumps(value, ensure_ascii=False)
    return json.dumps(value, ensure_ascii=False)


def _row_values(table: str, row: dict[str, Any]) -> tuple[Any, ...]:
    if table == "profiles":
        return (row.get("id"), row.get("display_name"), row.get("created_at"))
    if table == "user_settings":
        return (
            row.get("user_id"),
            row.get("chunk_size") or 4000,
            row.get("chunk_overlap") or 200,
            row.get("chunk_method") or "header",
            1 if row.get("has_api_token") else 0,
        )
    if table == "documents":
        return (
            row.get("id"),
            row.get("user_id"),
            row.get("original_filename") or "",
            row.get("mime_type"),
            row.get("size_bytes") or 0,
            row.get("storage_path") or "",
            row.get("status") or "uploaded",
            row.get("created_at"),
        )
    if table == "generation_runs":
        return (
            row.get("id"),
            row.get("user_id"),
            row.get("document_id"),
            row.get("status") or "pending",
            row.get("chunk_size") or 4000,
            row.get("chunk_overlap") or 200,
            row.get("chunk_method") or "header",
            row.get("error_message"),
            row.get("case_count") or 0,
            row.get("created_at"),
        )
    if table == "generation_chunks":
        return (
            row.get("id"),
            row.get("run_id"),
            row.get("user_id"),
            row.get("chunk_index") or 0,
            row.get("content_preview"),
            row.get("storage_path"),
            row.get("status"),
            row.get("retry_count") or 0,
            row.get("raw_response_path"),
            row.get("error_message"),
            row.get("created_at"),
        )
    if table == "test_cases":
        return (
            row.get("id"),
            row.get("run_id"),
            row.get("user_id"),
            row.get("name") or "",
            row.get("status") or "Approved",
            row.get("step") or "",
            row.get("expected_result") or "",
            row.get("sort_order") or 0,
            row.get("chunk_id"),
        )
    if table in {"user_prompts", "scenario_templates"}:
        return (
            row.get("id"),
            row.get("user_id"),
            row.get("name") or "",
            row.get("content") or "",
            row.get("created_at"),
            row.get("updated_at"),
        )
    if table == "document_chunks":
        return (
            row.get("id"),
            row.get("user_id"),
            row.get("document_id"),
            row.get("chunk_index") or 0,
            row.get("section_number"),
            row.get("section_path"),
            row.get("title"),
            row.get("content") or "",
            _json_text(row.get("metadata"), "{}"),
            _json_text(row.get("embedding"), "[]"),
        )
    return (
        row.get("id"),
        row.get("user_id"),
        row.get("source_type") or "template",
        row.get("test_case_id"),
        row.get("name") or "",
        row.get("status") or "Approved",
        row.get("step") or "",
        row.get("expected_result") or "",
        _json_text(row.get("tags"), "[]"),
        row.get("content") or "",
        _json_text(row.get("metadata"), "{}"),
        _json_text(row.get("embedding"), "[]"),
    )


def _headers(url: str, service: str, anon: str) -> dict[str, str]:
    key = service or anon
    return {
        "apikey": key if key.startswith("sb_") else anon or key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def _fetch_table(client: httpx.Client, rest: str, headers: dict[str, str], table: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    page = 1000
    while True:
        response = client.get(
            f"{rest}/{table}",
            headers={**headers, "Range": f"{offset}-{offset + page - 1}"},
            params={"select": "*"},
        )
        if response.status_code >= 400:
            raise SystemExit(f"{table}: HTTP {response.status_code} {response.text[:300]}")
        batch = response.json()
        if not isinstance(batch, list):
            raise SystemExit(f"{table}: unexpected payload")
        rows.extend(batch)
        if len(batch) < page:
            return rows
        offset += page


def _fetch_auth_users(client: httpx.Client, base: str, headers: dict[str, str]) -> list[dict[str, Any]]:
    response = client.get(f"{base}/auth/v1/admin/users", headers=headers, params={"page": 1, "per_page": 1000})
    if response.status_code >= 400:
        print(f"auth users skipped: HTTP {response.status_code}")
        return []
    body = response.json()
    users = body.get("users") if isinstance(body, dict) else None
    return list(users or [])


def _download_document_files(db: SqliteDatabase, base: str, headers: dict[str, str]) -> int:
    """Save extracted text next to the local document path. Storage first, then chunk text."""
    root = ROOT / "uploads" / "documents"
    bucket = (os.getenv("SUPABASE_DOCUMENTS_BUCKET") or "documents").strip()
    saved = 0
    rows = db.query("SELECT user_id, id, storage_path, original_filename FROM documents")
    with httpx.Client(timeout=60.0) as client:
        for row in rows:
            user_id, document_id = row["user_id"], row["id"]
            folder = root / user_id / document_id
            folder.mkdir(parents=True, exist_ok=True)
            text_url = (
                f"{base}/storage/v1/object/{bucket}/"
                f"{quote(user_id, safe='')}/{quote(document_id, safe='')}/extracted.txt"
            )
            text = ""
            try:
                response = client.get(text_url, headers=headers)
                if response.status_code < 400:
                    text = response.text
            except httpx.HTTPError:
                text = ""
            if not text.strip():
                chunks = db.query(
                    """
                    SELECT content FROM document_chunks
                    WHERE document_id = ? AND user_id = ?
                    ORDER BY chunk_index
                    """,
                    (document_id, user_id),
                )
                text = "\n\n".join(chunk["content"] for chunk in chunks if chunk["content"])
            if not text:
                continue
            (folder / "extracted.txt").write_text(text, encoding="utf-8")
            filename = Path(str(row["original_filename"] or "document.md")).name or "document.md"
            local_path = f"documents/{user_id}/{document_id}/{filename}"
            if row["storage_path"] != local_path:
                db.execute(
                    "UPDATE documents SET storage_path = ? WHERE id = ?",
                    (local_path, document_id),
                )
            saved += 1
    return saved


def main() -> None:
    load_dotenv(ROOT / ".env")
    base = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    anon = (os.getenv("SUPABASE_ANON_KEY") or "").strip()
    service = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not base or not (service or anon):
        raise SystemExit("SUPABASE_URL and a key are required to export.")
    headers = _headers(base, service, anon)
    rest = f"{base}/rest/v1"
    db = SqliteDatabase(default_sqlite_path())
    counts: dict[str, int] = {}
    with httpx.Client(timeout=60.0) as client:
        for table in TABLES:
            rows = _fetch_table(client, rest, headers, table)
            sql = _INSERTS[table]
            db.transaction([(sql, _row_values(table, row)) for row in rows])
            counts[table] = len(rows)
        for user in _fetch_auth_users(client, base, headers):
            email = str(user.get("email") or "").strip().lower()
            user_id = str(user.get("id") or "").strip()
            if not email or not user_id:
                continue
            db.execute(
                """
                INSERT INTO local_users (id, email, password_hash, password_salt)
                VALUES (?, ?, '', '')
                ON CONFLICT(email) DO UPDATE SET id = excluded.id
                WHERE password_hash = ''
                """,
                (user_id, email),
            )
            db.execute(
                "INSERT OR IGNORE INTO profiles (id, display_name, created_at) VALUES (?, ?, ?)",
                (user_id, email, user.get("created_at")),
            )
    saved = _download_document_files(db, base, headers)
    print(f"files {saved}")
    print(f"sqlite {db.path}")
    for name, count in counts.items():
        print(f"{name} {count}")
    emails = db.query("SELECT email, id FROM local_users ORDER BY email")
    print(f"local_users {len(emails)}")
    for row in emails:
        print(f"email {row['email']} id {row['id']}")


if __name__ == "__main__":
    main()
