"""HTML contract of the server-rendered pages. No Vite, no React bundle."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from app import create_app
from app.ui_auth import login_with_password
from core.errors import AppError
from core.messages import ERROR_MESSAGES

USER_ID = "11111111-1111-4111-8111-111111111111"
NAV = ("Генерация", "Чат", "Анализ логов", "Настройки", "Выйти")


class _FakeAi:
    def generate(self, system_prompt: str, user_content: str) -> str:
        return (
            "Name,Status,Step,Expected Result\n"
            "Login,Draft,Open page,Form is visible\n"
        )


@pytest.fixture()
def client():
    application = create_app(testing=True)
    application.extensions["ai_client"] = _FakeAi()
    application.extensions["rag_service"] = None
    return application.test_client()


def _login(client) -> None:
    with client.session_transaction() as sess:
        sess["user_id"] = USER_ID
        sess["email"] = "qa@example.com"
        sess["csrf"] = "csrf-test"


def _post(client, path: str, data: dict | None = None, **kwargs):
    payload = {"csrf": "csrf-test"}
    if data:
        payload.update(data)
    return client.post(path, data=payload, **kwargs)


def _assert_shell(html: str, title: str) -> None:
    assert f"<title>{title}" in html
    assert "app_nav.css" in html
    assert 'id="app-nav"' in html
    assert 'id="content"' in html
    for label in NAV:
        assert label in html
    lowered = html.lower()
    assert "vite" not in lowered
    assert "/assets/" not in html
    assert "react" not in lowered


def test_home_redirects_without_session(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.location.endswith("/login")


def test_login_page_has_no_app_nav(client):
    page = client.get("/login")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "<title>Вход — QA Assistant" in html
    assert 'id="email"' in html
    assert 'id="password"' in html
    assert 'id="app-nav"' not in html
    assert "vite" not in html.lower()


def test_login_rejects_bad_password(client, monkeypatch):
    def _fail(email: str, password: str) -> tuple[str, str]:
        raise AppError(code="UNAUTHORIZED", status_code=401, message="Неверный email или пароль.")

    monkeypatch.setattr("app.ui.login_with_password", _fail)
    with client.session_transaction() as sess:
        sess["csrf"] = "csrf-test"
    response = _post(client, "/login", {"email": "a@b.c", "password": "nope"})
    html = response.get_data(as_text=True)
    assert response.status_code == 401
    assert 'role="alert"' in html
    assert "Неверный" in html


def test_login_with_password_reads_token(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon")

    class _Response:
        status_code = 200

        def json(self):
            return {"access_token": "jwt-token"}

    monkeypatch.setattr("app.ui_auth.httpx.post", lambda *args, **kwargs: _Response())
    token, email = login_with_password("qa@example.com", "secret")
    assert token == "jwt-token"
    assert email == "qa@example.com"


def test_signed_in_pages_share_one_shell(client):
    _login(client)
    pages = {
        "/": "Генерация — QA Assistant",
        "/chat": "Чат — QA Assistant",
        "/logs": "Анализ логов — QA Assistant",
        "/settings": "Настройки — QA Assistant",
    }
    for path, title in pages.items():
        response = client.get(path)
        assert response.status_code == 200, path
        _assert_shell(response.get_data(as_text=True), title)


def test_home_form_controls(client):
    _login(client)
    html = client.get("/").get_data(as_text=True)
    assert 'id="requirements"' in html
    assert 'accept=".md,.pdf,.docx,.doc"' in html
    assert "required" in html
    assert 'id="task_name"' in html
    assert 'id="prompt"' in html
    assert 'id="template_text"' in html
    assert 'id="chunk_size"' in html
    assert 'id="chunk_overlap"' in html
    assert 'id="chunk_method"' in html
    assert ">Сгенерировать</button>" in html
    assert 'name="csrf"' in html
    assert 'id="prompt-library"' in html
    assert 'id="template-library"' in html
    assert "Управление промтами" in html
    assert "Управление шаблонами" in html
    assert "Добавить промт" in html
    assert "Добавить шаблон" in html


def test_generate_without_file_shows_alert(client):
    _login(client)
    response = _post(client, "/generate", {"task_name": "CRM", "prompt": "cases"})
    html = response.get_data(as_text=True)
    assert response.status_code == 400
    assert 'role="alert"' in html
    assert "Загрузите файл требований." in html
    assert 'value="CRM"' in html


def test_invalid_format_uses_tz_message(client):
    _login(client)
    response = _post(
        client,
        "/generate",
        {"requirements": (io.BytesIO(b"plain"), "notes.txt")},
    )
    html = response.get_data(as_text=True)
    assert response.status_code == 422
    assert ERROR_MESSAGES["INVALID_FORMAT"] in html


def test_empty_file_uses_tz_message(client):
    _login(client)
    response = _post(
        client,
        "/generate",
        {"requirements": (io.BytesIO(b""), "empty.md")},
    )
    html = response.get_data(as_text=True)
    assert response.status_code == 422
    assert ERROR_MESSAGES["EMPTY_FILE"] in html


def test_generate_renders_table_and_csv(client):
    _login(client)
    response = _post(
        client,
        "/generate",
        {
            "task_name": "CRM-E2E",
            "prompt": "positive",
            "requirements": (io.BytesIO(b"# Requirement\n\nUser can log in.\n"), "requirements.md"),
        },
    )
    html = response.get_data(as_text=True)
    assert response.status_code == 200, html
    assert 'id="results"' in html
    assert 'id="download-csv"' in html
    assert "Login" in html
    assert "Form is visible" in html
    assert "vite" not in html.lower()

    start = html.find('id="download-csv" href="') + len('id="download-csv" href="')
    href = html[start : html.find('"', start)]
    csv_response = client.get(href)
    body = csv_response.get_data(as_text=True)
    assert csv_response.status_code == 200
    assert "Name,Status,Step,Expected Result" in body
    assert "Login" in body


def test_task_name_is_escaped(client):
    _login(client)
    payload = "<script>alert('xss')</script>"
    response = _post(
        client,
        "/generate",
        {
            "task_name": payload,
            "prompt": payload,
            "requirements": (io.BytesIO(b"plain"), "notes.txt"),
        },
    )
    html = response.get_data(as_text=True)
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html


def test_post_without_csrf_is_rejected(client):
    _login(client)
    response = client.post("/generate", data={"task_name": "x"})
    assert response.status_code == 400
    assert "Неверный запрос" in response.get_data(as_text=True)


def test_chat_shows_the_reason_next_to_the_error(client):
    _login(client)

    class _FailingRag:
        def chat(self, **kwargs):
            raise AppError(
                code="API_UNAVAILABLE",
                status_code=502,
                cause="HTTP 500. llama-server process has terminated: signal: abort trap. Процесс модели сразу завершился.",
            )

    client.application.extensions["rag_service"] = _FailingRag()
    client.application.extensions["ai_client"] = _FakeAi()
    response = _post(client, "/chat", {"question": "почему упал чат"})
    html = response.get_data(as_text=True)
    assert response.status_code == 502
    assert ERROR_MESSAGES["API_UNAVAILABLE"] in html
    assert "Причина." in html
    assert "abort trap" in html
    assert 'role="alert"' in html


def test_missing_page_shows_reason(client):
    response = client.get("/no-such-page")
    html = response.get_data(as_text=True)
    assert response.status_code == 404
    assert ERROR_MESSAGES["NOT_FOUND"] in html
    assert "Причина." in html
    assert "/no-such-page" in html


def test_chat_requires_a_question(client):
    _login(client)
    html = client.get("/chat").get_data(as_text=True)
    assert 'id="question"' in html
    assert 'id="document_id"' in html
    response = _post(client, "/chat", {"question": "a"})
    assert response.status_code == 200
    assert "Введите вопрос." in response.get_data(as_text=True)


def test_logs_form_and_empty_text(client):
    _login(client)
    html = client.get("/logs").get_data(as_text=True)
    assert 'id="log_text"' in html
    assert 'id="scenario"' in html
    assert "general" in html
    response = _post(client, "/logs", {"log_text": "   ", "scenario": "general"})
    assert "пуст" in response.get_data(as_text=True).lower() or "empty" in response.get_data(as_text=True).lower()


def test_settings_switches_provider_flag(client):
    _login(client)
    page = client.get("/settings")
    html = page.get_data(as_text=True)
    assert 'id="provider"' in html
    assert "leopold" in html
    assert "ollama" in html
    assert 'name="has_api_token"' in html
    saved = _post(client, "/settings", {"action": "provider", "provider": "leopold"})
    body = saved.get_data(as_text=True)
    assert 'role="status"' in body
    assert "leopold" in body
    flagged = _post(client, "/settings", {"action": "token", "has_api_token": "1"})
    assert "Флаг токена сохранён" in flagged.get_data(as_text=True)


def test_logout_returns_to_login(client):
    _login(client)
    response = _post(client, "/logout")
    assert response.status_code == 302
    assert response.location.endswith("/login")
    home = client.get("/")
    assert home.status_code == 302


def test_css_wraps_nav_on_a_narrow_screen():
    css = Path("static/css/app_nav.css").read_text(encoding="utf-8")
    assert "@media (max-width: 720px)" in css
    assert "flex-wrap: wrap" in css
    assert "flex-direction: column" in css
    assert "--bg: #ffffff" in css
    assert "#7c3aed" in css
    assert "#f97316" in css


def test_chosen_file_is_inserted_into_the_prompt(client):
    _login(client)
    response = client.post(
        "/extract-text",
        data={
            "csrf": "csrf-test",
            "target": "requirements",
            "prompt": "",
            "file": (io.BytesIO(b"# Requirement\n\nUser can log in.\n"), "requirements.md"),
        },
    )
    body = response.get_json()
    assert response.status_code == 200, body
    assert "User can log in" in body["prompt"]
    assert "добавлен" in body["note"]

    marked = client.post(
        "/extract-text",
        data={
            "csrf": "csrf-test",
            "target": "requirements",
            "prompt": "До *Тут текст требований* после",
            "file": (io.BytesIO(b"# Requirement\n\nUser can log in.\n"), "requirements.md"),
        },
    )
    filled = marked.get_json()["prompt"]
    assert "User can log in" in filled
    assert "*Тут текст требований*" not in filled


def test_apply_template_keeps_the_existing_prompt(client):
    _login(client)
    response = client.post(
        "/apply-template",
        data={
            "csrf": "csrf-test",
            "prompt": "Инструкция\nПроверить тариф",
            "template_text": "1. Открыть карточку",
        },
    )
    body = response.get_json()
    assert response.status_code == 200, body
    assert body["prompt"].startswith("Инструкция\nПроверить тариф")
    assert "Открыть карточку" in body["prompt"]
    assert "сохранён" in body["note"]


def test_library_save_and_use_fills_the_form(client):
    _login(client)
    saved = _post(
        client,
        "/library/prompt",
        {"name": "Маркер", "content": "Проверь *Тут текст требований*"},
    )
    assert saved.status_code == 302
    page = client.get("/").get_data(as_text=True)
    assert "Маркер" in page
    start = page.find("use_prompt=")
    item_id = page[start + len("use_prompt=") : page.find('"', start)]
    used = client.get(f"/?use_prompt={item_id}")
    assert "Проверь *Тут текст требований*" in used.get_data(as_text=True)

    empty = _post(client, "/library/template", {"name": "", "content": "текст"})
    assert empty.status_code == 422
    assert "Укажите имя" in empty.get_data(as_text=True)
