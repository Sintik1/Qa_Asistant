"""Shared fixtures for UI / security Selenium tests."""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

import pytest
from werkzeug.serving import make_server

USER_ID = "11111111-1111-4111-8111-111111111111"


class _LayoutAi:
    def generate(self, system_prompt: str, user_content: str) -> str:
        return (
            "Name,Status,Step,Expected Result\n"
            "Login,Draft,Open page,Form is visible\n"
        )


@pytest.fixture(scope="session")
def base_url() -> str:
    """Flask pages. Set QA_ASSISTANT_BASE_URL to point at an already running app."""
    external = os.environ.get("QA_ASSISTANT_BASE_URL", "").strip()
    if external:
        yield external.rstrip("/")
        return

    from flask import redirect, session

    from app import create_app

    application = create_app(testing=True)
    application.extensions["ai_client"] = _LayoutAi()
    application.extensions["rag_service"] = None

    @application.get("/e2e-login")
    def e2e_login():
        session["user_id"] = USER_ID
        session["email"] = "qa@example.com"
        return redirect("/")

    server = make_server("127.0.0.1", 0, application)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()


@pytest.fixture
def driver():
    pytest.importorskip("selenium")
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1280,900")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    # Stable downloads for CSV assertions if needed later
    download_dir = tempfile.mkdtemp(prefix="qa_assistant_dl_")
    prefs = {
        "download.default_directory": download_dir,
        "download.prompt_for_download": False,
    }
    options.add_experimental_option("prefs", prefs)

    # Selenium Manager (bundled with Selenium 4.6+) — no webdriver_manager.
    browser = webdriver.Chrome(options=options)
    browser.set_page_load_timeout(30)
    browser.implicitly_wait(0)  # explicit waits only — anti-flaky
    yield browser
    browser.quit()


@pytest.fixture
def logged_in(driver, base_url: str):
    from pages.auth_page import AuthPage

    AuthPage(driver, base_url).ensure_logged_in()
    return driver


@pytest.fixture
def sample_md_file(tmp_path: Path) -> Path:
    path = tmp_path / "requirements.md"
    path.write_text("# Requirement\n\nUser can log in.\n", encoding="utf-8")
    return path


@pytest.fixture
def empty_marker_file(tmp_path: Path) -> Path:
    path = tmp_path / "empty_requirements.md"
    path.write_text("x", encoding="utf-8")
    return path
