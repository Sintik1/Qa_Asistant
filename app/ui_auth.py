"""Email login against Supabase Auth for the server-rendered pages."""

from __future__ import annotations

import os

import httpx

from core.errors import AppError


def login_with_password(email: str, password: str) -> tuple[str, str]:
    """Return ``(access_token, email)`` from Supabase, or from SQLite when that backend is on."""
    if (os.getenv("PERSIST_BACKEND") or "").strip().lower() == "sqlite":
        from infrastructure.sqlite_store import login_local

        return login_local(email, password)
    base = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    anon = os.getenv("SUPABASE_ANON_KEY", "").strip()
    if not base or not anon:
        raise AppError(
            code="UNAUTHORIZED",
            status_code=503,
            message="В .env не заданы SUPABASE_URL и SUPABASE_ANON_KEY.",
        )
    try:
        response = httpx.post(
            f"{base}/auth/v1/token?grant_type=password",
            headers={"apikey": anon, "Content-Type": "application/json"},
            json={"email": email, "password": password},
            timeout=30.0,
        )
    except httpx.HTTPError as exc:
        raise AppError(code="API_UNAVAILABLE", status_code=502, message="Supabase Auth недоступен.") from exc
    if response.status_code >= 400:
        raise AppError(code="UNAUTHORIZED", status_code=401, message="Неверный email или пароль.")
    body = response.json()
    token = str(body.get("access_token") or "").strip()
    if not token:
        raise AppError(code="UNAUTHORIZED", status_code=401, message="Supabase не вернул токен.")
    return token, email
