#!/usr/bin/env python3
"""Запуск QA Assistant из корня проекта."""
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)

from app import app  # noqa: E402


def _run(port, use_reloader):
    app.run(
        debug=True,
        host="127.0.0.1",
        port=port,
        threaded=True,
        use_reloader=use_reloader,
    )


def main():
    port = int(os.getenv("PORT", "5000"))
    use_reloader = os.getenv("FLASK_USE_RELOADER", "").lower() in ("1", "true", "yes")
    if os.name == "nt" and os.getenv("FLASK_USE_RELOADER") is None:
        use_reloader = False

    print("Запуск веб-приложения...")
    print(f"Откройте в браузере: http://127.0.0.1:{port}")
    print("(если localhost долго грузится — используйте 127.0.0.1)")
    print("Для остановки нажмите Ctrl+C")

    try:
        _run(port, use_reloader)
    except OSError as exc:
        if "Address already in use" in str(exc) or "10048" in str(exc):
            alt = port + 1
            print(f"Порт {port} занят. Пробуем {alt}...")
            print(f"Откройте: http://127.0.0.1:{alt}")
            _run(alt, use_reloader)
        else:
            raise


if __name__ == "__main__":
    main()
