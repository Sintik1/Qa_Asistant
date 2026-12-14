import os
import sys
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module


def _fake_prompt_engine(**_kwargs):
    return {
        "full_prompt": "stub prompt",
        "quality": {"score": 80, "issues": [], "recommendations": []},
        "project_context": {"project_id": "default"},
        "prompt_blocks": {},
    }


def _fake_simulate(_prompt, debug_file_path=None, **_kwargs):
    # Имитируем успешный ответ ИИ
    return [
        {
            "Name": "Smoke Case 1",
            "Status": "Approved",
            "Step": "Открыть страницу",
            "Expected Result": "Страница открыта",
        },
        {
            "Name": "Smoke Case 1",
            "Status": "Approved",
            "Step": "Нажать кнопку",
            "Expected Result": "Кнопка сработала",
        },
    ]


def _prepare_test_env(monkeypatch, tmp_path):
    uploads_dir = tmp_path / "uploads"
    pending_dir = uploads_dir / "pending"
    os.makedirs(pending_dir, exist_ok=True)

    monkeypatch.setattr(app_module, "UPLOAD_FOLDER", str(uploads_dir))
    monkeypatch.setattr(app_module, "PENDING_FOLDER", str(pending_dir))
    monkeypatch.setattr(app_module, "build_smart_prompt_engine", _fake_prompt_engine)
    monkeypatch.setattr(app_module, "simulate_neural_network_processing", _fake_simulate)

    # Побочные эффекты обучения/отчетов глушим для smoke
    monkeypatch.setattr(app_module, "add_learning_example", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_module, "add_feedback_item", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_module, "update_project_context_after_feedback", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_module, "add_anti_example", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_module, "run_continual_learning_cycle", lambda *args, **kwargs: {"status": "ok"})

    app_module.app.config.update(TESTING=True)
    return app_module.app.test_client(), str(pending_dir)


def test_health_smoke():
    app_module.app.config.update(TESTING=True)
    client = app_module.app.test_client()

    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data.get("status") == "ok"


def test_process_and_download_smoke(monkeypatch, tmp_path):
    client, _pending_dir = _prepare_test_env(monkeypatch, tmp_path)

    resp = client.post("/process", data={"prompt": "Smoke prompt", "project_id": "default"})
    assert resp.status_code == 200
    payload = resp.get_json()

    assert payload["success"] is True
    assert payload.get("token")
    assert payload.get("run_id")
    assert isinstance(payload.get("preview_test_cases"), list)
    assert len(payload["preview_test_cases"]) >= 1

    token = payload["token"]
    dl = client.get(f"/download-result/{token}")
    assert dl.status_code == 200
    body = dl.data.decode("utf-8", errors="ignore")
    assert "Name;Status;Step;Expected Result" in body
    assert "Smoke Case 1" in body


def test_large_prompt_uses_chunk_mode(monkeypatch, tmp_path):
    client, _pending_dir = _prepare_test_env(monkeypatch, tmp_path)
    monkeypatch.setattr(app_module.chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(app_module.chunk_config, "SINGLE_MAX", 1000)
    monkeypatch.setattr(app_module.chunk_config, "CHUNK_TARGET_CHARS", 800)
    monkeypatch.setattr(app_module.chunk_config, "CHUNK_SECTION_SOFT_MAX", 1000)
    monkeypatch.setattr(app_module.chunk_config, "CHUNK_MIN_CHARS", 0)

    prompt = (
        "Сгенерируй тест-кейсы только по требованиям.\n\n"
        "Текст требований\n"
        + ("Проверить работу требования по документу. " * 120)
    )

    resp = client.post("/process", data={"prompt": prompt, "project_id": "default"})

    assert resp.status_code == 200
    processing = resp.get_json().get("processing") or {}
    assert processing.get("mode") == "chunked"
    assert processing.get("chunks_total", 0) > 1


def test_large_final_prompt_forces_chunk_mode(monkeypatch, tmp_path):
    client, _pending_dir = _prepare_test_env(monkeypatch, tmp_path)
    monkeypatch.setattr(app_module.chunk_config, "chunking_enabled", lambda: True)
    monkeypatch.setattr(app_module.chunk_config, "SINGLE_MAX", 1000)
    monkeypatch.setattr(app_module.chunk_config, "CHUNK_TARGET_CHARS", 800)
    monkeypatch.setattr(app_module.chunk_config, "CHUNK_MIN_CHARS", 0)

    calls = []

    def long_prompt_engine(**_kwargs):
        return {
            "full_prompt": "Большой итоговый prompt. " * 80,
            "quality": {"score": 80, "issues": [], "recommendations": []},
            "project_context": {"project_id": "default"},
            "prompt_blocks": {},
        }

    def simulate(_prompt, debug_file_path=None, **kwargs):
        calls.append(kwargs)
        return [
            {
                "Name": "Основные требования",
                "Status": "Approved",
                "Step": "Проверить требование",
                "Expected Result": "Требование выполняется",
            }
        ]

    monkeypatch.setattr(app_module, "build_smart_prompt_engine", long_prompt_engine)
    monkeypatch.setattr(app_module, "simulate_neural_network_processing", simulate)

    resp = client.post(
        "/process",
        data={
            "prompt": "Сгенерируй тест-кейсы. Текст требований Проверить настройку акции.",
            "project_id": "default",
        },
    )

    assert resp.status_code == 200
    processing = resp.get_json().get("processing") or {}
    assert processing.get("mode") == "chunked"
    assert processing.get("chunks_total") == 1
    assert calls
    assert calls[0].get("chunk_mode") is True


def test_extract_text_deletes_uploaded_file_after_parse(monkeypatch, tmp_path):
    client, _pending_dir = _prepare_test_env(monkeypatch, tmp_path)
    seen_paths = []

    def fake_extract(path, clean_text_func=None):
        assert os.path.exists(path)
        seen_paths.append(path)
        return "Извлечённый текст требований"

    monkeypatch.setattr(app_module, "extract_text_from_word_document", fake_extract)

    resp = client.post(
        "/extract-text",
        data={"file": (BytesIO(b"fake-doc"), "requirements.docx")},
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["text"] == "Извлечённый текст требований"
    assert seen_paths
    assert all(not os.path.exists(path) for path in seen_paths)


def test_process_deletes_uploaded_requirements_after_parse(monkeypatch, tmp_path):
    client, _pending_dir = _prepare_test_env(monkeypatch, tmp_path)
    seen_paths = []

    def fake_extract_word(path, clean_text_func=None):
        assert os.path.exists(path)
        seen_paths.append(path)
        return "Требования из файла", []

    monkeypatch.setattr(app_module, "extract_text_and_tables_from_word", fake_extract_word)

    resp = client.post(
        "/process",
        data={
            "prompt": "Сгенерируй тест-кейсы. *Тут текст требований*",
            "project_id": "default",
            "requirements_file": (BytesIO(b"fake-doc"), "requirements.docx"),
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 200
    assert seen_paths
    assert all(not os.path.exists(path) for path in seen_paths)


def test_confirm_and_reject_smoke(monkeypatch, tmp_path):
    client, pending_dir = _prepare_test_env(monkeypatch, tmp_path)

    # 1) confirm flow
    resp_confirm_src = client.post("/process", data={"prompt": "Confirm prompt", "project_id": "default"})
    assert resp_confirm_src.status_code == 200
    token_confirm = resp_confirm_src.get_json()["token"]

    confirm = client.post(f"/confirm-result/{token_confirm}", json={"rating": 9, "comment": "ok"})
    assert confirm.status_code == 200
    confirm_data = confirm.get_json()
    assert confirm_data["success"] is True

    # pending файл после confirm остается (confirmed=true)
    pending_path_confirm = os.path.join(pending_dir, f"{token_confirm}.json")
    assert os.path.exists(pending_path_confirm)

    # 2) reject flow
    resp_reject_src = client.post("/process", data={"prompt": "Reject prompt", "project_id": "default"})
    assert resp_reject_src.status_code == 200
    token_reject = resp_reject_src.get_json()["token"]

    reject = client.post(f"/reject-result/{token_reject}", json={"comment": "not ok", "rating": 2})
    assert reject.status_code == 200
    reject_data = reject.get_json()
    assert reject_data["success"] is True

    # pending файл после reject удаляется
    pending_path_reject = os.path.join(pending_dir, f"{token_reject}.json")
    assert not os.path.exists(pending_path_reject)


def test_requirements_assessment_analyze_smoke(monkeypatch, tmp_path):
    """Регрессия: analyze не падает с NameError (parse_assessment_response импортирован)."""
    uploads_dir = tmp_path / "uploads"
    ra_pending = uploads_dir / "pending" / "requirements_assessment"
    ra_pending.mkdir(parents=True)

    monkeypatch.setattr(app_module, "UPLOAD_FOLDER", str(uploads_dir))
    monkeypatch.setattr(app_module, "PENDING_FOLDER", str(uploads_dir / "pending"))
    monkeypatch.setattr(app_module, "RA_PENDING_FOLDER", str(ra_pending))

    sample = (
        '{"language_detected":"ru","unclear_formulations":["Неясная формулировка"],'
        '"functional_requirements":["Настроить подписку"],'
        '"testing_estimation":{"base_days":5,"buffer_days":2,"total_days":7}}'
    )
    monkeypatch.setattr(app_module, "call_leopold_assessment_api", lambda *_a, **_k: sample)

    app_module.app.config.update(TESTING=True)
    client = app_module.app.test_client()

    resp = client.post(
        "/requirements-assessment/analyze",
        json={"document_text": "Требования к подписке", "language": "auto"},
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)
    payload = resp.get_json()
    assert payload["success"] is True
    assert payload.get("token")
    assert payload.get("preview_html")
    assert payload.get("analysis", {}).get("issues") is not None
