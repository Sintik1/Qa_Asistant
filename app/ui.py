"""Server-rendered pages. No Node, no frontend build."""

from __future__ import annotations

import csv
import io
import secrets

from flask import (
    Blueprint,
    current_app,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from app.ui_auth import login_with_password
from core.doc_reader import extract_text
from core.error_cause import describe_upstream_error
from core.errors import AppError
from core.log_analyzer import SCENARIO_PROMPTS, analyze_log_text
from core.messages import ERROR_MESSAGES
from core.models import CreateRunCommand
from core.prompt_placeholders import (
    REQUIREMENTS_PLACEHOLDERS,
    TEMPLATE_PLACEHOLDERS,
    fill_prompt_placeholders,
    insert_requirements_text,
    insert_template_text,
)
from core.services import GenerationService
from integrations.ai_client import activate_ai_provider, persist_ai_provider

ui_bp = Blueprint("ui", __name__)


def _ensure_csrf() -> str:
    token = str(session.get("csrf") or "")
    if not token:
        token = secrets.token_urlsafe(24)
        session["csrf"] = token
    return token


@ui_bp.app_context_processor
def _csrf_context() -> dict[str, str]:
    return {"csrf": _ensure_csrf()}


@ui_bp.before_request
def _csrf_guard():
    if request.method != "POST":
        return
    if request.form.get("csrf") != session.get("csrf"):
        return render_template(
            "error.html",
            error="Неверный запрос",
            cause="Сессия устарела. Обновите страницу и отправьте форму ещё раз.",
            email=getattr(g, "user_email", None) or session.get("email"),
        ), 400


def _failure(exc: BaseException) -> tuple[str, str | None]:
    if isinstance(exc, AppError):
        return exc.message or "", exc.cause
    return ERROR_MESSAGES["INTERNAL_ERROR"], describe_upstream_error(exc)


def _logged_in() -> bool:
    return bool(getattr(g, "user_id", None))


def _require_login():
    if _logged_in():
        return None
    return redirect(url_for("ui.login"))


_LIBRARY_SERVICES = {
    "prompt": "prompt_library_service",
    "template": "template_library_service",
}


def _index_extras(prompt: str = "", template_text: str = "", *, honor_query: bool = False) -> dict:
    prompts: list = []
    templates: list = []
    selected = ""
    if getattr(g, "user_id", None):
        prompts = current_app.extensions["prompt_library_service"].list_for_user(g.user_id)
        templates = current_app.extensions["template_library_service"].list_for_user(g.user_id)
    if honor_query:
        use_prompt = (request.args.get("use_prompt") or "").strip()
        use_template = (request.args.get("use_template") or "").strip()
        if use_prompt:
            match = next((item for item in prompts if item.id == use_prompt), None)
            if match is not None:
                prompt = match.content
        if use_template:
            match = next((item for item in templates if item.id == use_template), None)
            if match is not None:
                template_text = match.content
                selected = match.id
    return {
        "prompt": prompt,
        "template_text": template_text,
        "prompts": prompts,
        "templates": templates,
        "selected_template_id": selected,
        "prompt_draft_name": "",
        "prompt_draft_content": "",
        "template_draft_name": "",
        "template_draft_content": "",
    }


def _generation_service() -> GenerationService:
    return GenerationService(
        current_app.extensions["runs_repo"],
        current_app.extensions["docs_repo"],
        current_app.extensions["cases_repo"],
        current_app.extensions.get("ai_client"),
        current_app.extensions.get("document_service"),
        rag_service=current_app.extensions.get("rag_service"),
    )


def _cases_csv(cases) -> io.BytesIO:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Name", "Status", "Step", "Expected Result"])
    for case in cases:
        writer.writerow([case.name, case.status, case.step, case.expected_result])
    payload = io.BytesIO(("\ufeff" + buffer.getvalue()).encode("utf-8"))
    payload.seek(0)
    return payload


@ui_bp.get("/login")
def login():
    if _logged_in():
        return redirect(url_for("ui.home"))
    return render_template("login.html", error=None, cause=None)


@ui_bp.post("/login")
def login_submit():
    email = (request.form.get("email") or "").strip()
    password = request.form.get("password") or ""
    try:
        token, mail = login_with_password(email, password)
    except AppError as exc:
        status = exc.status_code if 400 <= exc.status_code < 600 else 400
        message, cause = _failure(exc)
        return render_template("login.html", error=message, cause=cause), status
    session["access_token"] = token
    session["email"] = mail
    return redirect(url_for("ui.home"))


@ui_bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("ui.login"))


@ui_bp.get("/")
def home():
    gate = _require_login()
    if gate:
        return gate
    return render_template(
        "index.html",
        email=g.user_email or session.get("email") or "",
        error=None,
        cause=None,
        cases=None,
        run_id=None,
        task_name="",
        **_index_extras(request.args.get("prompt") or "", honor_query=True),
    )


@ui_bp.post("/library/<kind>")
def library_create(kind: str):
    gate = _require_login()
    if gate:
        return gate
    service_name = _LIBRARY_SERVICES.get(kind)
    if service_name is None:
        return render_template(
            "error.html",
            error=ERROR_MESSAGES["NOT_FOUND"],
            cause=kind,
            email=g.user_email or session.get("email") or "",
        ), 404
    name = request.form.get("name") or ""
    content = request.form.get("content") or ""
    try:
        current_app.extensions[service_name].create(g.user_id, name, content)
    except AppError as exc:
        message, cause = _failure(exc)
        extras = _index_extras()
        if kind == "prompt":
            extras["prompt_draft_name"] = name
            extras["prompt_draft_content"] = content
        else:
            extras["template_draft_name"] = name
            extras["template_draft_content"] = content
        return render_template(
            "index.html",
            email=g.user_email or session.get("email") or "",
            error=message,
            cause=cause,
            cases=None,
            run_id=None,
            task_name="",
            **extras,
        ), exc.status_code
    return redirect(url_for("ui.home"))


@ui_bp.post("/library/<kind>/<item_id>/delete")
def library_delete(kind: str, item_id: str):
    gate = _require_login()
    if gate:
        return gate
    service_name = _LIBRARY_SERVICES.get(kind)
    if service_name is None:
        return render_template(
            "error.html",
            error=ERROR_MESSAGES["NOT_FOUND"],
            cause=kind,
            email=g.user_email or session.get("email") or "",
        ), 404
    try:
        current_app.extensions[service_name].delete(item_id, g.user_id)
    except AppError as exc:
        message, cause = _failure(exc)
        return render_template(
            "index.html",
            email=g.user_email or session.get("email") or "",
            error=message,
            cause=cause,
            cases=None,
            run_id=None,
            task_name="",
            **_index_extras(),
        ), exc.status_code
    return redirect(url_for("ui.home"))


@ui_bp.post("/extract-text")
def extract_for_prompt():
    """Read the chosen file and return the prompt with that text inserted."""
    gate = _require_login()
    if gate:
        return jsonify({"error": "Требуется авторизация."}), 401
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "Загрузите файл."}), 400
    target = (request.form.get("target") or "requirements").strip()
    current_prompt = request.form.get("prompt") or ""
    try:
        extracted = extract_text(upload.filename, upload.read())
    except AppError as exc:
        message, cause = _failure(exc)
        return jsonify({"error": message, "cause": cause}), exc.status_code
    markers = TEMPLATE_PLACEHOLDERS if target == "template" else REQUIREMENTS_PLACEHOLDERS
    had_marker = any(marker.lower() in current_prompt.lower() for marker in markers)
    if target == "template":
        prompt = insert_template_text(current_prompt, extracted.text)
        template_text = extracted.text
    else:
        prompt = insert_requirements_text(current_prompt, extracted.text)
        template_text = request.form.get("template_text") or ""
    note = (
        f"Текст файла вставлен вместо маркера ({extracted.char_count} симв.)."
        if had_marker
        else f"Текст файла добавлен в промпт ({extracted.char_count} симв.)."
    )
    return jsonify(
        {
            "text": extracted.text,
            "prompt": prompt,
            "template_text": template_text,
            "char_count": extracted.char_count,
            "filename": upload.filename,
            "note": note,
        }
    )


@ui_bp.post("/apply-template")
def apply_template():
    """Insert a saved template into the current prompt and keep the rest of it."""
    gate = _require_login()
    if gate:
        return jsonify({"error": "Требуется авторизация."}), 401
    current_prompt = request.form.get("prompt") or ""
    template = (request.form.get("template_text") or "").strip()
    if not template:
        return jsonify({"error": "У шаблона нет текста."}), 400
    merged = insert_template_text(current_prompt, template)
    had_marker = any(marker.lower() in current_prompt.lower() for marker in TEMPLATE_PLACEHOLDERS)
    if not current_prompt.strip():
        note = "Шаблон записан в промпт."
    elif had_marker:
        note = "Шаблон вставлен вместо маркера. Остальной промпт сохранён."
    else:
        note = "Шаблон добавлен в конец промпта. Прежний текст сохранён."
    return jsonify(
        {
            "prompt": merged,
            "template_text": template,
            "template_id": (request.form.get("template_id") or "").strip(),
            "note": note,
        }
    )


@ui_bp.post("/generate")
def generate():
    gate = _require_login()
    if gate:
        return gate
    upload = request.files.get("requirements")
    prompt = request.form.get("prompt") or ""
    task_name = (request.form.get("task_name") or "").strip()
    template_text = (request.form.get("template_text") or "").strip()
    template_file = request.files.get("template_file")
    if template_file and template_file.filename:
        extracted = extract_text(template_file.filename, template_file.read())
        template_text = "\n\n".join(part for part in (template_text, extracted.text) if part.strip())
    extras = _index_extras(prompt, template_text)
    extras["selected_template_id"] = (request.form.get("selected_template_id") or "").strip()
    context = {
        "email": g.user_email or session.get("email") or "",
        "task_name": task_name,
        "error": None,
        "cause": None,
        "cases": None,
        "run_id": None,
        **extras,
    }
    if upload is None or not upload.filename:
        context["error"] = "Загрузите файл требований."
        return render_template("index.html", **context), 400
    try:
        chunk_size = int(request.form.get("chunk_size") or 4000)
        chunk_overlap = int(request.form.get("chunk_overlap") or 200)
    except ValueError:
        context["error"] = "Размер чанка и перекрытие должны быть числами."
        return render_template("index.html", **context), 400
    try:
        doc, text, _count = current_app.extensions["document_service"].upload_and_extract(
            user_id=g.user_id,
            filename=upload.filename,
            data=upload.read(),
            mime_type=upload.mimetype,
        )
        filled = fill_prompt_placeholders(prompt, requirements_text=text, template_text=template_text)
        run = current_app.extensions["run_service"].create(
            CreateRunCommand(
                user_id=g.user_id,
                document_id=doc.id,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
                chunk_method=(request.form.get("chunk_method") or "header").strip() or "header",
            )
        )
        _run, cases = _generation_service().generate(
            run.id,
            g.user_id,
            requirements_text=text,
            task_name=task_name or None,
            prompt=filled,
            template_text=template_text or None,
        )
    except Exception as exc:
        context["error"], context["cause"] = _failure(exc)
        status = exc.status_code if isinstance(exc, AppError) else 500
        return render_template("index.html", **context), status
    context["cases"] = cases
    context["run_id"] = run.id
    context["prompt"] = filled or prompt
    return render_template("index.html", **context)


@ui_bp.get("/runs/<run_id>/csv")
def download_csv(run_id: str):
    gate = _require_login()
    if gate:
        return gate
    try:
        cases = current_app.extensions["testcase_service"].list_for_run(run_id, g.user_id)
    except AppError as exc:
        return render_template(
            "index.html",
            email=g.user_email or session.get("email") or "",
            error=exc.message,
            cause=exc.cause,
            cases=None,
            run_id=None,
            task_name="",
            **_index_extras(),
        ), exc.status_code
    return send_file(
        _cases_csv(cases),
        mimetype="text/csv; charset=utf-8",
        as_attachment=True,
        download_name="test-cases.csv",
    )


@ui_bp.get("/chat")
def chat_page():
    gate = _require_login()
    if gate:
        return gate
    docs = current_app.extensions["document_service"].list_for_user(g.user_id)
    return render_template(
        "chat.html",
        email=g.user_email or session.get("email") or "",
        documents=docs,
        turns=session.get("chat_turns") or [],
        error=None,
        cause=None,
    )


@ui_bp.post("/chat")
def chat_submit():
    gate = _require_login()
    if gate:
        return gate
    question = (request.form.get("question") or "").strip()
    document_id = (request.form.get("document_id") or "").strip() or None
    include_cases = request.form.get("include_cases") == "1"
    docs = current_app.extensions["document_service"].list_for_user(g.user_id)
    turns = list(session.get("chat_turns") or [])
    error = None
    cause = None
    status = 200
    if len(question) < 2:
        error = "Введите вопрос."
    else:
        rag = current_app.extensions.get("rag_service")
        ai = current_app.extensions.get("ai_client")
        try:
            if rag is None or ai is None:
                raise AppError(code="MISSING_TOKEN", status_code=503)
            result = rag.chat(
                user_id=g.user_id,
                question=question,
                document_id=document_id,
                include_cases=include_cases,
                ai_generate=ai.generate,
            )
            turns.append(
                {
                    "question": question,
                    "answer": result.get("answer") or "",
                    "citations": result.get("citations") or [],
                }
            )
            session["chat_turns"] = turns[-20:]
        except Exception as exc:
            error, cause = _failure(exc)
            status = exc.status_code if isinstance(exc, AppError) else 500
    return render_template(
        "chat.html",
        email=g.user_email or session.get("email") or "",
        documents=docs,
        turns=session.get("chat_turns") or turns,
        error=error,
        cause=cause,
    ), status


@ui_bp.get("/logs")
def logs_page():
    gate = _require_login()
    if gate:
        return gate
    return render_template(
        "logs.html",
        email=g.user_email or session.get("email") or "",
        scenarios=list(SCENARIO_PROMPTS),
        log_text="",
        result=None,
        error=None,
        cause=None,
    )


@ui_bp.post("/logs")
def logs_submit():
    gate = _require_login()
    if gate:
        return gate
    log_text = request.form.get("log_text") or ""
    scenario = (request.form.get("scenario") or "general").strip() or "general"
    result = None
    error = None
    cause = None
    status = 200
    try:
        result = analyze_log_text(
            log_text,
            current_app.extensions.get("ai_client"),
            source="page",
            scenario=scenario,
        )
    except Exception as exc:
        error, cause = _failure(exc)
        status = exc.status_code if isinstance(exc, AppError) else 500
    return render_template(
        "logs.html",
        email=g.user_email or session.get("email") or "",
        scenarios=list(SCENARIO_PROMPTS),
        log_text=log_text,
        result=result,
        error=error,
        cause=cause,
    ), status


@ui_bp.get("/settings")
def settings_page():
    gate = _require_login()
    if gate:
        return gate
    settings = current_app.extensions["settings_service"].get(g.user_id)
    ai = current_app.extensions.get("ai_settings")
    return render_template(
        "settings.html",
        email=g.user_email or session.get("email") or "",
        settings=settings,
        provider=getattr(ai, "provider", ""),
        model=getattr(ai, "model", ""),
        message=None,
        error=None,
        cause=None,
    )


@ui_bp.post("/settings")
def settings_submit():
    gate = _require_login()
    if gate:
        return gate
    action = request.form.get("action") or "token"
    message = None
    error = None
    cause = None
    if action == "provider":
        provider = (request.form.get("provider") or "").strip().lower()
        try:
            ai_settings, client = activate_ai_provider(provider)
        except ValueError:
            error = "Не удалось переключить провайдер."
            cause = "Допустимы только ollama и leopold."
            ai_settings = current_app.extensions.get("ai_settings")
        else:
            current_app.extensions["ai_settings"] = ai_settings
            current_app.extensions["ai_client"] = client
            if not current_app.config.get("TESTING"):
                persist_ai_provider(ai_settings.provider)
            message = f"Провайдер переключён: {ai_settings.provider}."
    else:
        flag = request.form.get("has_api_token") == "1"
        current_app.extensions["settings_service"].update(g.user_id, {"has_api_token": flag})
        message = "Флаг токена сохранён. Сам ключ лежит только в .env сервера."
    settings = current_app.extensions["settings_service"].get(g.user_id)
    ai = current_app.extensions.get("ai_settings")
    return render_template(
        "settings.html",
        email=g.user_email or session.get("email") or "",
        settings=settings,
        provider=getattr(ai, "provider", ""),
        model=getattr(ai, "model", ""),
        message=message,
        error=error,
        cause=cause,
    )
