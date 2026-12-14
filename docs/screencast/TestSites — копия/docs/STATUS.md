# Status

## 1) Актуальный статус: что выполнено

### По плану реализации (`IMPLEMENTATION_PLAN.md`)
- **A1 выполнен**: добавлен `run_id` для `/process`, логирование привязано к `run_id`, `run_id` возвращается в API-ответах.
- **A2 выполнен**: добавлены per-run debug-артефакты в `uploads/debug/<run_id>/`:
  - `raw_ai.txt`
  - `request.json`
  - `response.json`
  - `processed.csv`
- **A3 выполнен**: добавлен каркас регрессионного датасета:
  - `tests/fixtures/README.md`
  - `tests/fixtures/manifest.json`
  - `tests/fixtures/docs/.gitkeep`
  - `tools/check_fixture_manifest.py`
- **A4 выполнен**: унифицирован контракт ошибок API через `api_error_response(...)`.
  Ошибки приведены к формату:
  - `success=false`
  - `error_code`
  - `message`
  - `run_id`
  - `details` (опционально)
  - `error` (для обратной совместимости фронта)
- **t13 выполнен**: добавлены автотесты контракта ошибок:
  - `tests/test_api_error_contract.py`
  - покрыты сценарии TC-003/TC-004/TC-005 + forced PROCESS_ERROR.
- **t14 выполнен**: добавлен smoke-набор happy-path API:
  - `tests/test_api_smoke.py`
  - покрыты `/health`, `/process`, `download-result`, `confirm-result`, `reject-result`.
- **t16 выполнен**: добавлены golden-тесты парсинга CSV:
  - `tests/test_csv_parser_golden.py`
  - покрыты fenced CSV, запятые в `Step`, дубли заголовка.
- **t17 выполнен**: golden-набор парсинга CSV расширен на edge-cases:
  - экранированные кавычки в полях,
  - многострочные значения в `Step`,
  - fallback для частично/полностью битого CSV.
- **t18 выполнен**: выполнен этап B1 (декомпозиция интеграции Leopold):
  - добавлен модуль `integrations/leopold_client.py`,
  - в `app.py` `call_leopold_api` стал тонкой оберткой над модулем,
  - внешнее поведение API сохранено.
- **t19 выполнен**: выполнен этап B2 (декомпозиция parse engine):
  - добавлен модуль `core/parse_engine.py`,
  - в `app.py` парсер (`parse_ai_response_to_test_cases`, `parse_csv_line_flexible`, `extract_test_cases_from_text`, `get_fallback_test_cases`) подключен через тонкие обертки,
  - внешнее поведение парсинга сохранено.
- **t20 выполнен**: выполнен этап B3 (декомпозиция table engine):
  - добавлен модуль `core/table_engine.py`,
  - в `app.py` функции `consolidate_table_test_cases`, `build_table_driven_test_cases`, `remove_ai_table_row_cases` подключены через тонкие обертки,
  - внешнее поведение табличной пост-обработки сохранено.
- **t21 выполнен**: выполнен этап B4 (декомпозиция document reader):
  - добавлен модуль `core/doc_reader.py`,
  - в `app.py` функции `iter_block_items`, `extract_text_and_tables_from_docx`, `extract_table_text`, `extract_text_from_docx` подключены через тонкие обертки,
  - внешнее поведение парсинга `.docx` (разделы + таблицы + мета) сохранено.
- **t22 выполнен**: выполнен этап B5 (декомпозиция CSV writer):
  - добавлен модуль `core/csv_writer.py`,
  - в `app.py` функция `generate_csv` подключена через тонкую обертку,
  - сохранено поведение по разбиению многострочных `Step` на несколько строк CSV (группировка по `Name/Status`).
- **t23 выполнен**: выполнен этап B6 (декомпозиция prompt builder):
  - добавлен модуль `core/prompt_builder.py`,
  - в `app.py` функции `build_smart_prompt_engine` и `update_project_context_after_feedback` подключены через тонкие обертки,
  - поведение сборки промта (quality/context/few-shot/anti-examples/instruction) сохранено.

### Дополнительно выполнено по ходу стабилизации
- Убран fallback-чанкинг по 504 (по вашему запросу).
- Скорректирована фильтрация AI-кейсов по таблицам, чтобы не удалялись обычные кейсы.
- Удалены устаревшие/лишние файлы (старые YAGPT-артефакты, пустые файлы, старые debug-логи в `uploads/`).

---

## 2) Следующий этап

### Текущий следующий шаг (из backlog)
- **Блок B завершён**: модульная декомпозиция без смены поведения выполнена (B1–B6).
- **В плане (Sprint 2, блок E)**: **Coverage Audit Agent** — проверка сгенерированных кейсов на покрытие и соответствие ТЗ (rule-based MVP → LLM-verifier по чанкам). См. `docs/IMPLEMENTATION_PLAN.md`, блок E.

### Что именно делаем в этом этапе
Приоритет по качеству генерации на больших ТЗ: сначала **E1–E3** (локальный индекс + matcher + отчёт в UI), затем блок D (Playwright codegen) или параллельно по ресурсам. Перед стартом — прогнать ручной мини-регресс из раздела 3.

---

## 3) Что нужно протестировать сейчас (актуально после спринтов B1–B5)

Цель: убедиться, что **после модульной декомпозиции** (B1–B5) поведение не изменилось:
- интеграция Leopold,
- парсинг ответа ИИ,
- табличная пост-обработка,
- чтение `.docx` (текст+таблицы+разделы),
- генерация CSV (включая **многострочные Step** и группировку по `Name/Status`).

### 3.1 Мини-регресс (ручной, 10–15 минут)

**B-M01: `/process` (happy path) + предпросмотр**
- **Шаги**: через UI отправить запрос с `.docx` (желательно “текст + таблицы”).
- **Ожидаем**: в ответе `success=true`, есть `run_id`, `token`, открывается полный preview.

**B-M02: debug-артефакты per-run**
- **Шаги**: открыть `uploads/debug/<run_id>/`.
- **Ожидаем**: есть `raw_ai.txt`, `request.json`, `response.json`, `processed.csv` и они не пустые.

**B-M03: “не только таблицы”**
- **Шаги**: сравнить `raw_ai.txt` и `processed.csv` на наличие обычных (не-табличных) кейсов + табличных кейсов.
- **Ожидаем**: в `processed.csv` есть оба типа.

**B-M04: многострочные Step не “схлопываются”**
- **Шаги**: найти кейс, где Step логически идет пунктами/строками; открыть `processed.csv` и проверить строки.
- **Ожидаем**: Step разбит на **несколько строк CSV** внутри одного тест-кейса (с пустыми `Name/Status` на продолжениях), а не в одну “склейку”.

**B-M05: preview == download**
- **Шаги**: скачать CSV по `GET /download-result/<token>` и сравнить с preview.
- **Ожидаем**: содержимое совпадает по смыслу, колонки не “съехали”.

### 3.2 Автотесты (обязательно)

**B-A01: контракт ошибок API**
- `python -m pytest -q tests/test_api_error_contract.py`

**B-A02: smoke happy-path API (моки)**
- `python -m pytest -q tests/test_api_smoke.py`

**B-A03: golden парсинга (включая битый CSV)**
- `python -m pytest -q tests/test_csv_parser_golden.py`

### 3.3 Критерий “готово к следующему этапу”
- Пройдены **B-M01..B-M05**.
- Проходят **B-A01..B-A03**.
- Нет регрессии по: таблицам, многострочным шагам, preview/download, контракту ошибок.
