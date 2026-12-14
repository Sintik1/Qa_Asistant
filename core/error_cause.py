"""Short, safe text for why an upstream call failed. Shown next to the error."""

from __future__ import annotations

import re

_SECRET = re.compile(r"(?i)(bearer\s+)\S+|(api[_-]?key|token|password|secret)(\s*[:=]\s*)\S+")


def redact_cause(text: str) -> str:
    cleaned = _SECRET.sub(r"\1\3[скрыто]", text) if text else ""
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:400]


def describe_upstream_error(exc: BaseException) -> str:
    """Turn a network or model failure into one sentence for the page."""
    name = type(exc).__name__
    request = getattr(exc, "request", None)
    url = str(getattr(request, "url", "") or "")
    if name == "ConnectError":
        target = url or "сервисом"
        return f"Нет соединения с {target}."
    if "Timeout" in name:
        return "Сервис не ответил вовремя."

    response = getattr(exc, "response", None)
    if response is not None:
        return describe_response(response)

    hint = _hint(str(exc))
    text = redact_cause(str(exc))
    if hint and hint not in text:
        text = f"{text} {hint}".strip()
    return text or name


def describe_response(response: object) -> str:
    status = getattr(response, "status_code", None)
    detail = _response_detail(response)
    hint = _hint(detail)
    parts = [part for part in (f"HTTP {status}." if status else "", detail, hint) if part]
    return redact_cause(" ".join(parts))


def _response_detail(response: object) -> str:
    body = ""
    try:
        payload = response.json()  # type: ignore[attr-defined]
    except Exception:
        payload = None
    if isinstance(payload, dict):
        raw = payload.get("error") or payload.get("message") or ""
        if isinstance(raw, dict):
            raw = raw.get("message") or raw.get("error") or ""
        body = str(raw)
    if not body:
        body = str(getattr(response, "text", "") or "")
    return redact_cause(body)


def _hint(detail: str) -> str:
    lowered = detail.lower()
    if "abort trap" in lowered or "built for macos 14" in lowered:
        return (
            "Процесс модели сразу завершился. Установленная Ollama собрана для macOS 14 и не запускается на macOS 13."
        )
    if "model" in lowered and "not found" in lowered:
        return "Такая модель не скачана в Ollama."
    return ""
