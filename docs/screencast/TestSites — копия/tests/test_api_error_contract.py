import app as app_module


def _assert_error_contract(data):
    assert isinstance(data, dict)
    assert data.get("success") is False
    assert isinstance(data.get("error_code"), str) and data.get("error_code")
    assert isinstance(data.get("message"), str) and data.get("message")
    assert isinstance(data.get("run_id"), str) and data.get("run_id")
    # Поле оставлено для обратной совместимости с текущим фронтом
    assert isinstance(data.get("error"), str) and data.get("error")


def _client():
    app_module.app.config.update(TESTING=True)
    return app_module.app.test_client()


def test_extract_text_without_file_returns_unified_error_contract():
    client = _client()
    resp = client.post("/extract-text")

    assert resp.status_code == 400
    data = resp.get_json()
    _assert_error_contract(data)
    assert data["error_code"] == "FILE_NOT_FOUND"


def test_confirm_result_with_fake_token_returns_unified_error_contract():
    client = _client()
    resp = client.post("/confirm-result/fake-token-123", json={})

    assert resp.status_code == 404
    data = resp.get_json()
    _assert_error_contract(data)
    assert data["error_code"] == "RESULT_NOT_FOUND"


def test_download_result_with_fake_token_returns_unified_error_contract():
    client = _client()
    resp = client.get("/download-result/fake-token-123")

    assert resp.status_code == 404
    data = resp.get_json()
    _assert_error_contract(data)
    assert data["error_code"] == "RESULT_NOT_FOUND"


def test_process_internal_error_returns_unified_error_contract(monkeypatch):
    client = _client()

    def _fake_prompt_engine(**_kwargs):
        return {
            "full_prompt": "stub prompt",
            "quality": {"score": 0, "issues": [], "recommendations": []},
            "project_context": {},
        }

    def _fake_simulate(_prompt, debug_file_path=None):
        raise Exception("forced test error")

    monkeypatch.setattr(app_module, "build_smart_prompt_engine", _fake_prompt_engine)
    monkeypatch.setattr(app_module, "simulate_neural_network_processing", _fake_simulate)

    resp = client.post("/process", data={"prompt": "test", "project_id": "default"})

    assert resp.status_code == 500
    data = resp.get_json()
    _assert_error_contract(data)
    assert data["error_code"] == "PROCESS_ERROR"
