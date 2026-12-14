# IMPLEMENTATION PLAN

## Цель
Запустить эволюцию текущего `TestSites` в `AI_Tester` по безопасным инкрементам без поломки текущего production-flow.

## Формат работы
- Спринт: 1-2 недели.
- Каждая задача: `DoD + тесты + демо`.
- Не меняем поведение "втихую": сначала стабилизация, потом новые возможности.

---

## Sprint 1 (Этап 0 + начало Этапа 1)

### Блок A. Stabilization (приоритет P0)

#### A1. Ввести run_id для каждой обработки `/process`
- Описание:
  - Генерировать `run_id` в начале запроса.
  - Прокидывать его в ключевые логи.
- DoD:
  - В логах каждого запроса есть один `run_id`.
  - По `run_id` видно весь путь: `input -> AI -> parse -> csv -> preview`.

#### A2. Стандартизировать debug-артефакты
- Описание:
  - Сохранять файлы в `uploads/debug/<run_id>/`:
    - `request.json`
    - `response.json`
    - `raw_ai.txt`
    - `processed.csv`
- DoD:
  - Для каждого успешного/неуспешного запуска есть полный набор артефактов.
  - Нет перезаписи `last_ai_response.txt` между разными запусками.

#### A3. Контрольный датасет документов
- Описание:
  - Собрать `tests/fixtures/docs/` (10-15 файлов):
    - простые документы;
    - документы с таблицами;
    - длинные документы;
    - "плохие" входы.
- DoD:
  - Есть manifest с описанием каждого файла и ожидаемыми проверками.

#### A4. Контракт ошибок API
- Описание:
  - Привести ответы ошибок к единому виду:
    - `error_code`, `message`, `run_id`, `details`.
- DoD:
  - Все error-ответы API возвращают одинаковую схему.

---

### Блок B. Модульная декомпозиция (начало, без изменения поведения)

#### B1. Вынести Leopold-клиент
- Описание:
  - Новый модуль: `app/integrations/leopold_client.py`.
  - Вынести логику вызова API, retry, timeout, parse ответа.
- DoD:
  - `app.py` не содержит сетевой логики Leopold.
  - Поведение 1-в-1 с текущим.

#### B2. Вынести парсер AI-ответа
- Описание:
  - Новый модуль: `app/core/parse_engine.py`.
  - Функции: `parse_ai_response_to_test_cases`, `parse_csv_line_flexible`, `get_fallback_test_cases`.
- DoD:
  - Парсер отделен от Flask-роутов.

#### B3. Вынести табличную обработку
- Описание:
  - Новый модуль: `app/core/table_engine.py`.
  - Функции: `extract_*_table*`, `build_table_driven_test_cases`, `remove_ai_table_row_cases`.
- DoD:
  - Логика таблиц не смешана с роутом `/process`.

---

### Блок C. Минимальная автоматизация тестов

#### C1. Добавить базовый pytest
- Описание:
  - Подключить `pytest`.
  - Написать smoke-тесты для:
    - `/health`
    - `/process` (mock AI)
    - `/confirm-result`
    - `/reject-result`
- DoD:
  - Тесты запускаются локально одной командой.

#### C2. Golden-tests для CSV парсинга
- Описание:
  - Набор входов `raw_ai.txt` -> ожидаемый `test_cases`.
- DoD:
  - Проверяется корректность обработки запятых в `Step` и переносов.

---

## Sprint 2 (Этап 2 MVP AI_Tester)

### Блок E. Coverage Audit Agent — проверка кейсов на соответствие ТЗ (приоритет P1)

**Контекст:** при больших документах и чанкинге Leopold может генерировать кейсы, слабо привязанные к тексту требований, дублировать разделы и пропускать пункты. Сейчас `quality_check_input` оценивает только объём входа, а не покрытие. Матрица «требование → тест-кейс» из HLD не реализована автоматически.

**Цель:** агент (локальные правила + опционально Leopold) проверяет сгенерированные кейсы на **покрытие документа**, **соответствие формулировкам** и **лишние/выдуманные** кейсы; выдаёт отчёт до или после Confirm.

#### E1. Requirement Index (локально, без ИИ)
- Описание:
  - Модуль `core/coverage_index.py`: из `requirements_text` + `tables_meta` построить реестр проверяемых единиц.
  - Источники: нумерованные пункты (`1.`, `1.2.`, `FR-05`), заголовки разделов (`doc_reader` / `chunk_plan`), строки таблиц (`tables_meta.data_rows`).
  - Формат: `{ id, section, text, source: prose|table_row|heading }`.
- DoD:
  - На fixture-документах индекс содержит ожидаемое число пунктов.
  - Unit-тесты: `tests/test_coverage_index.py`.

#### E2. Детерминированный matcher (rule-based)
- Описание:
  - Модуль `core/coverage_matcher.py`: сопоставление `test_cases` с пунктами индекса.
  - Якоря: номер требования в Name/Step, ключевые термины, table-driven строки (100% покрытие таблицы локально).
  - Флаги: `covered`, `uncovered`, `unanchored` (кейс без опоры в ТЗ), `over_covered` (несколько кейсов на один пункт).
- DoD:
  - Отчёт JSON: `coverage_pct`, списки ID, привязка `requirement_id → [case indexes]`.
  - Не вызывает Leopold.

#### E3. API и UI (MVP-отчёт)
- Описание:
  - `POST /coverage-audit` — вход: `token` (pending после `/process`) или `{ requirements_text, test_cases, tables_meta }`.
  - Ответ: JSON-отчёт + опционально HTML-блок в модалке preview.
  - Кнопка «Проверить покрытие» на `/process-ui` (не блокирует Confirm).
- DoD:
  - После генерации QA видит: % покрытия, список непокрытых пунктов, подозрительные кейсы.
  - Артефакт: `uploads/debug/<run_id>/coverage_report.json`.

#### E4. LLM-verifier по чанкам (Leopold, v2)
- Описание:
  - Модуль `integrations/leopold_coverage_client.py` — отдельный system prompt (strict, без best-effort).
  - Сверка зеркалит чанкинг: фрагмент ТЗ + кейсы из `chunk_N_cases.json` → JSON `{ covered, missing, hallucinated, mismatched }`.
  - Склейка отчётов по чанкам в итоговую матрицу трассировки.
  - Переключатель отката: `COVERAGE_LLM_VERIFY=0|1` (default 0 на MVP, 1 после обкатки).
- DoD:
  - На пилотном ТЗ отчёт согласован с rule-based matcher (расхождения помечены).
  - Per-chunk debug: `chunk_N_coverage.json`.

#### E5. Экспорт и интеграция в flow (v2)
- Описание:
  - XLSX/CSV матрица трассировки «требование → тест-кейс(ы)» (аналог Test IT export).
  - Опционально: второй прогон генерации только по непокрытым разделам (`regenerate_gaps`).
  - Опционально: предупреждение в preview при `coverage_pct < COVERAGE_MIN_PCT`.
- DoD:
  - Экспорт скачивается с именем `Покрытие.<task_name>.xlsx`.
  - Документировано в `OPERATIONS_MANUAL.md`.

**Зависимости:** A2 (debug per run), чанкинг (`chunk_plan.json`, `chunk_N_cases.json`), table_engine.

**Связь с другими инициативами:**
- Section-first chunking (не рвать раздел) — улучшает и генерацию, и аудит.
- Strict system prompt для чанков генерации — снижает `hallucinated` до аудита.

**Риски:** субъективность «достаточно покрыто»; 150k+ ТЗ — только чанкинг + merge отчётов; пункты без номеров — якорь по заголовку + началу текста.

---

### Блок D. Генерация исполняемых автотестов

#### D1. TestCase -> Playwright/Pytest codegen
- Описание:
  - Новый модуль: `app/generation/playwright_codegen.py`.
  - Из `test_cases` строить `.py` тесты по шаблону.
- DoD:
  - На входных кейсах генерируются валидные тест-файлы.

#### D2. Runner для запуска тестов
- Описание:
  - Новый модуль: `app/execution/runner.py`.
  - Запуск pytest в изолированной директории.
- DoD:
  - На выходе есть `report.json` + логи.

#### D3. Endpoint для запуска
- Описание:
  - `POST /run-generated-tests`.
  - `GET /run-status/<run_id>`.
  - `GET /run-report/<run_id>`.
- DoD:
  - Полный цикл "генерация -> запуск -> отчет" работает через API.

---

## Sprint 3 (Этап 3 и далее)
- **Coverage Audit Agent v3**: автономный цикл Generate → Audit → Regenerate gaps → Re-audit (max 2 итерации).
- Section-first chunking (1 раздел = 1 чанк, без `hard_split` посередине раздела).
- Очереди запусков (Redis + worker).
- Jira integration.
- CI/CD pipeline integration.
- Risk-based regression.
- UI self-healing (DOM-first), далее CV fallback.

---

## Definition of Done (глобальный)
- Нет регрессии текущего flow генерации CSV.
- Новая функциональность покрыта тестами.
- Есть документация по запуску и диагностике.
- Есть демо-сценарий для QA и бизнеса.

---

## Команды (планируемые)
- Запуск backend: `python app.py`
- Запуск тестов: `pytest -q`
- Запуск в docker: `docker compose up --build`

