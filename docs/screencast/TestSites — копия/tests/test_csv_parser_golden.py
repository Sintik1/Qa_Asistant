import app as app_module


def _prepare_upload_dir(monkeypatch, tmp_path):
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(app_module, "UPLOAD_FOLDER", str(uploads_dir))


def test_parse_fenced_csv(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = """```csv
Name,Status,Step,Expected Result
Case 1,Approved,Открыть страницу,Страница открыта
```"""

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) >= 1
    assert cases[0]["Name"] == "Case 1"
    assert cases[0]["Status"] == "Approved"
    assert "Открыть страницу" in cases[0]["Step"]
    assert "Страница открыта" in cases[0]["Expected Result"]


def test_parse_step_with_comma_keeps_expected_result(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = """Name,Status,Step,Expected Result
Case 2,Approved,Проверить, что форма открывается,Форма открыта"""

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) >= 1
    assert cases[0]["Name"] == "Case 2"
    assert cases[0]["Status"] == "Approved"
    assert "Проверить, что форма открывается" in cases[0]["Step"]
    assert "Форма открыта" in cases[0]["Expected Result"]


def test_parse_leopold_empty_status_with_comma_in_step(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = '''Name,Status,Step,Expected Result
"Функционал постановки",,Проверить, что маршрут доступен,Маршрут доступен'''

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) == 1
    assert cases[0]["Status"] == "Approved"
    assert cases[0]["Step"].startswith("Проверить, что")
    assert cases[0]["Expected Result"] == "Маршрут доступен"


def test_parse_comma_in_name_repairs_status_shift(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = """Name,Status,Step,Expected Result
Реализовать передачу в АСРЗ, а также получение всех комментариев,,Проверить, что кнопка доступна,Кнопка доступна"""

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) == 1
    assert "а также получение всех комментариев" in cases[0]["Name"]
    assert cases[0]["Status"] == "Approved"
    assert "кнопка доступна" in cases[0]["Step"].lower()
    assert "Кнопка доступна" in cases[0]["Expected Result"]


def test_parse_skips_duplicate_header_row(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = """Name,Status,Step,Expected Result
Name,Status,Step,Expected Result
Case 3,Approved,Нажать кнопку,Кнопка нажимается"""

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) == 1
    assert cases[0]["Name"] == "Case 3"
    assert cases[0]["Expected Result"] == "Кнопка нажимается"


def test_parse_escaped_quotes_in_step(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = (
        'Name,Status,Step,Expected Result\n'
        'Case 4,Approved,"Проверить кнопку ""Подключить""",Кнопка доступна'
    )

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) >= 1
    assert cases[0]["Name"] == "Case 4"
    assert 'Подключить' in cases[0]["Step"]
    assert cases[0]["Expected Result"] == "Кнопка доступна"


def test_parse_multiline_step_in_quotes(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = (
        'Name,Status,Step,Expected Result\n'
        'Case 5,Approved,"Шаг 1: открыть страницу\n'
        'Шаг 2: нажать кнопку",Операция выполнена'
    )

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) >= 1
    assert cases[0]["Name"] == "Case 5"
    assert "Шаг 1: открыть страницу" in cases[0]["Step"]
    assert "Шаг 2: нажать кнопку" in cases[0]["Step"]
    assert "Операция выполнена" in cases[0]["Expected Result"]


def test_parse_leopold_empty_status_with_comma_in_expected(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = """Name,Status,Step,Expected Result
Отмена заявки,,Проверить, что CRM блокирует заявку до ttReply).,Запрос на закрытие отправлен, заявка заблокирована."""

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) == 1
    assert cases[0]["Step"].endswith("ttReply).")
    assert "Запрос на закрытие отправлен" in cases[0]["Expected Result"]
    assert "заявка заблокирована" in cases[0]["Expected Result"]
    assert "Запрос" not in cases[0]["Step"]


def test_parse_leopold_wink_equipment_row(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = '''Name,Status,Step,Expected Result
"[Обращения] Запрет",,Проверить, что кнопка заблокирована для всех видов оборудования, кроме оборудования для услуги Wink ТВ Онлайн., Кнопка заблокирована для всех видов оборудования, кроме Wink ТВ Онлайн.'''

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) == 1
    assert cases[0]["Step"].rstrip().endswith("Wink ТВ Онлайн.")
    assert cases[0]["Step"].lower().startswith("проверить")
    assert "Кнопка" in cases[0]["Expected Result"]
    assert '.""' not in cases[0]["Step"]


def test_parse_broken_csv_returns_fallback(monkeypatch, tmp_path):
    _prepare_upload_dir(monkeypatch, tmp_path)
    ai_response = "### broken response ###\n{not a csv payload}\n--end--"

    cases = app_module.parse_ai_response_to_test_cases(ai_response)
    assert len(cases) == 1
    assert cases[0]["Status"] == "Error"
    assert "парс" in (cases[0]["Name"] + " " + cases[0]["Step"]).lower()
