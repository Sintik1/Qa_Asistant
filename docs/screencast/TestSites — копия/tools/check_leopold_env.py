#!/usr/bin/env python3
"""Диагностика чтения LEOPOLD_TOKEN / LEOPOLD_API_URL из .env."""
from __future__ import annotations

import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from integrations.leopold_config import leopold_config_status, get_leopold_token, get_leopold_api_url  # noqa: E402


def main() -> int:
    status = leopold_config_status()
    print("=== Leopold config diagnostic ===")
    for key, value in status.items():
        print(f"{key}: {value}")
    print()
    print("resolved API URL:", get_leopold_api_url())
    token = get_leopold_token()
    print("resolved token length:", len(token))
    if not token:
        print("FAIL: токен пустой — заполните LEOPOLD_TOKEN в .env и перезапустите приложение")
        return 1
    print("OK: токен прочитан (значение не выводится)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
