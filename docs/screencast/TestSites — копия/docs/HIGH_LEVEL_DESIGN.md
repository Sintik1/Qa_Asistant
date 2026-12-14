# High Level Design (HLD) — QA Assistant (TestSites)

**Версия:** 2026-06-17  
**Статус:** актуально для реализованного MVP + roadmap  
**Аудитория:** QA-lead, аналитики, разработка, архитекторы  
**Связанные документы:** `INTEGRATION_ARCHITECTURE.md`, `FULL_REGRESSION.md`, `CHUNKING_DESIGN.md`, `ASYNC_JOBS_ARCHITECTURE.md`, `OPERATIONS_MANUAL.md`

---

## 1. Назначение документа

HLD описывает систему **QA Assistant** на уровне:

- бизнес-целей и границ продукта;
- функциональных и нефункциональных требований;
- архитектуры и реализации по модулям;
- потоков данных и интеграций;
- **матрицы трассировки «требование → фича → тест-кейс»** для полного регрессионного покрытия.

Документ предназначен для написания тест-кейсов (ручных и автоматических), которые покрывают **весь реализованный функционал** и отделяют **запланированные, но не реализованные** возможности.

---

## 2. Краткое описание продукта

**QA Assistant** — веб-приложение на Flask для QA-инженеров, которое:

1. **Генерирует тест-кейсы** из документов требований (ФД/HLD/ТЗ) через Leopold API и выгружает CSV для импорта в Zephyr Scale / Test IT.
2. **Выполняет предоценку требований** — анализ качества ТЗ, рисков, оценку трудозатрат с выгрузкой отчёта (TXT/DOCX/PDF/JSON).
3. **Накапливает обратную связь** (OK / Not OK) для улучшения промптов (few-shot, anti-examples, project context) без дообучения весов модели.

**Единственный LLM-провайдер:** Leopold API (`Qwen/Qwen2.5-72B-Instruct`).

---

## 3. Стейкхолдеры и роли

| Роль | Потребность |
|------|-------------|
| QA-инженер | Быстрый черновик тест-кейсов и предоценки из ТЗ |
| QA-lead | Регресс, качество CSV, импорт в TMS, метрики пилота |
| Разработчик | Поддержка парсера, чанкинга, интеграции Leopold |
| DevOps | Docker, healthcheck, volumes, `.env` |
| Архитектор | Масштабирование, async jobs (roadmap) |

---

## 4. Контекст системы

```mermaid
flowchart LR
    QA[QA-инженер] --> UI[Browser UI]
    UI --> APP[QA Assistant Flask]
    APP --> LEOPOLD[Leopold API]
    APP --> FILES[(data/*.json uploads/)]
    QA --> ZEPHYR[Jira Zephyr / Test IT]
    APP -.->|CSV / отчёты| QA
    QA --> ZEPHYR
```

**Вне scope приложения (ручные шаги QA):**

- Импорт CSV в Zephyr (delimiter `;`, UTF-8 BOM).
- Импорт XLSX регресс-плана в Test IT.
- Продакшен SSO (MVP — mock login/register UI).

---

## 5. Функциональные требования (FR)

### 5.1. Модуль «Написание тест-кейсов»

| ID | Требование | Приоритет | Статус |
|----|------------|-----------|--------|
| FR-TC-01 | Загрузка файла требований `.docx` / `.doc` | Must | Реализовано |
| FR-TC-02 | Опциональная загрузка шаблонов сценариев `.docx` / `.doc` | Should | Реализовано |
| FR-TC-03 | Ввод и сохранение промта; библиотека промтов (CRUD) | Must | Реализовано |
| FR-TC-04 | Выбор `project_id` для контекста и обучения | Should | Реализовано |
| FR-TC-05 | Поле «Название задачи» для имени скачиваемого CSV | Should | Реализовано |
| FR-TC-06 | Генерация тест-кейсов через Leopold (`POST /process`) | Must | Реализовано |
| FR-TC-07 | Предпросмотр результата в модальном окне до фиксации | Must | Реализовано |
| FR-TC-08 | Confirm (OK) → learning + feedback + continual learning | Must | Реализовано |
| FR-TC-09 | Reject (Not OK) → anti-example + feedback | Must | Реализовано |
| FR-TC-10 | Скачивание CSV: `Тест кейсы.<задача>.csv`, `;`, UTF-8 BOM | Must | Реализовано |
| FR-TC-11 | Table-driven кейсы из таблиц ТЗ без вызова ИИ | Must | Реализовано |
| FR-TC-12 | Удаление дублей табличных кейсов из ответа ИИ | Must | Реализовано |
| FR-TC-13 | Проактивный чанкинг больших ТЗ (режимы single/chunked/blocked) | Must | Реализовано |
| FR-TC-14 | Частичный результат при падении отдельных чанков (warnings) | Should | Реализовано |
| FR-TC-15 | Короткие Name в CSV (без абзацев-требований) | Should | Реализовано |
| FR-TC-16 | Debug-артефакты per `run_id` в `uploads/debug/<run_id>/` | Should | Реализовано |
| FR-TC-17 | Извлечение текста из документа без генерации (`POST /extract-text`) | Could | Реализовано |
| FR-TC-18 | Асинхронная очередь нескольких файлов | Could | **Не реализовано** (см. `ASYNC_JOBS_ARCHITECTURE.md`) |
| FR-TC-19 | Coverage Audit Agent: покрытие кейсов vs ТЗ, матрица трассировки | Should | **Не реализовано** (см. `IMPLEMENTATION_PLAN.md` блок E) |

### 5.2. Модуль «Предоценка требований»

| ID | Требование | Приоритет | Статус |
|----|------------|-----------|--------|
| FR-RA-01 | Парсинг PDF, DOCX, DOC, MD, TXT в textarea | Must | Реализовано |
| FR-RA-02 | Ручное редактирование текста перед анализом | Must | Реализовано |
| FR-RA-03 | Черновик формы в `sessionStorage` | Should | Реализовано |
| FR-RA-04 | Анализ через Leopold (`POST /requirements-assessment/analyze`) | Must | Реализовано |
| FR-RA-05 | Предпросмотр HTML + редактируемый JSON анализа | Must | Реализовано |
| FR-RA-06 | Confirm / Reject предоценки | Must | Реализовано |
| FR-RA-07 | Выгрузка TXT, DOCX, PDF, JSON с именем `Предоценка и анализ требований.<задача>.<fmt>` | Must | Реализовано |
| FR-RA-08 | Поле «Название задачи» / fallback на имя файла | Should | Реализовано |
| FR-RA-09 | Выбор языка анализа: auto / ru / en | Should | Реализовано |
| FR-RA-10 | Чанкинг предоценки для больших ТЗ | Could | **Не реализовано** |

### 5.3. Обучение и качество (Learning loop)

| ID | Требование | Приоритет | Статус |
|----|------------|-----------|--------|
| FR-LRN-01 | Сохранение подтверждённых примеров в `learning_examples.json` | Must | Реализовано |
| FR-LRN-02 | Сохранение anti-examples в `anti_examples.json` | Must | Реализовано |
| FR-LRN-03 | Feedback с рейтингом и комментарием в `feedback.json` | Must | Реализовано |
| FR-LRN-04 | Few-shot selection по похожести + project context | Must | Реализовано |
| FR-LRN-05 | Anti-examples block в промпте | Should | Реализовано |
| FR-LRN-06 | Quality score входного промта в ответе `/process` | Should | Реализовано |
| FR-LRN-07 | Continual learning cycle (dedup, report) | Should | Реализовано |
| FR-LRN-08 | CRUD project contexts | Could | Реализовано |

### 5.4. Инфраструктура и UI

| ID | Требование | Приоритет | Статус |
|----|------------|-----------|--------|
| FR-INF-01 | `GET /health` для Docker/K8s | Must | Реализовано |
| FR-INF-02 | Docker + volumes `uploads/`, `data/` | Should | Реализовано |
| FR-INF-03 | Единый контракт ошибок API (`error_code`, `message`, `run_id`) | Must | Реализовано |
| FR-INF-04 | Навигация между модулями (тест-кейсы / предоценка) | Must | Реализовано |
| FR-INF-05 | UI login/register (MVP, без серверной сессии) | Could | Реализовано |
| FR-INF-06 | Прокси регистрации `POST /api/register` | Could | Реализовано |

---

## 6. Нефункциональные требования (NFR)

| ID | Требование | Метрика / критерий |
|----|------------|-------------------|
| NFR-01 | Доступность Leopold | Retry 3× на 502/503/504 и timeout с backoff |
| NFR-02 | Большие ТЗ без единого 504 | Чанкинг при прозе > `CHUNK_SINGLE_MAX` (default 12 000) |
| NFR-03 | Время ответа UI | Sync `/process` — до завершения всех чанков (минуты) |
| NFR-04 | Безопасность секретов | `LEOPOLD_TOKEN` только в `.env`; не в debug JSON |
| NFR-05 | Кодировка CSV | UTF-8 BOM; delimiter `;` для Zephyr |
| NFR-06 | Очистка uploads | Исходники DOCX удаляются после `/process`; pending сохраняется |
| NFR-07 | Идемпотентность confirm | Повторный confirm не дублирует learning (best-effort) |
| NFR-08 | Параллельные пользователи | MVP: 5–10 на одном инстансе; race на JSON-файлах возможен |
| NFR-09 | Наблюдаемость | `run_id` в логах и debug-папке |
| NFR-10 | Откат чанкинга | `CHUNKING_ENABLED=0` |

---

## 7. Архитектура (логические слои)

```mermaid
flowchart TB
    subgraph Presentation
        T1[index.html]
        T2[requirements_assessment.html]
        T3[login / register]
    end

    subgraph API["Flask API — app.py"]
        R1[/process family/]
        R2[/requirements-assessment/]
        R3[/learning & libraries/]
        R4[/health/]
    end

    subgraph Core
        C1[document_loader + doc_reader]
        C2[prompt_builder]
        C3[chunk_planner + chunk_processor + chunk_merge]
        C4[table_engine]
        C5[parse_engine + csv_row_repair]
        C6[csv_writer + download_names]
        C7[assessment_report]
        C8[text_sanitizer + text_sections]
    end

    subgraph Integrations
        I1[leopold_client]
        I2[leopold_assessment_client]
    end

    subgraph Persistence
        P1[data/*.json]
        P2[uploads/pending]
        P3[uploads/debug]
    end

    Presentation --> API
    API --> Core
    Core --> Integrations
    Core --> Persistence
    Integrations --> LEOPOLD[Leopold API]
```

### 7.1. Каталог компонентов

| Компонент | Файл(ы) | Ответственность |
|-----------|---------|-----------------|
| HTTP gateway | `app.py` | Роуты, оркестрация, pending tokens |
| Document ingest | `core/document_loader.py`, `doc_reader.py`, `doc_legacy_reader.py` | DOCX/DOC/PDF/MD/TXT → текст + tables_meta |
| Text sanitize | `core/text_sanitizer.py` | Очистка мусора из legacy `.doc` |
| Section / chunk | `core/text_sections.py`, `chunk_*.py` | Нарезка прозы, план, merge, dedupe |
| Prompt engine | `core/prompt_builder.py` | Quality, few-shot, anti-examples, context |
| Table engine | `core/table_engine.py` | Table-driven кейсы, антидубли ИИ |
| Parse / CSV | `core/parse_engine.py`, `csv_row_repair.py`, `csv_writer.py` | Leopold CSV → структура → экспорт |
| Download names | `core/download_names.py` | Имена файлов по задаче |
| Assessment | `core/assessment_report.py`, `requirements_assessment.py` | Отчёты предоценки |
| Leopold TC | `integrations/leopold_client.py` | Вызов API тест-кейсов |
| Leopold RA | `integrations/leopold_assessment_client.py` | Вызов API предоценки |

---

## 8. Ключевые потоки

### 8.1. Генерация тест-кейсов (happy path)

```mermaid
sequenceDiagram
    participant U as QA
    participant UI as index.html
    participant API as POST /process
    participant DOC as document_loader
    participant CH as chunk_processor
    participant TBL as table_engine
    participant PR as prompt_builder
    participant L as Leopold
    participant P as uploads/pending

    U->>UI: Файл + промт + task_name
    UI->>API: multipart/form-data
    API->>DOC: extract text + tables_meta
    API->>CH: build_chunk_plan
    alt single
        API->>PR: build_smart_prompt_engine
        API->>L: один запрос
    else chunked
        CH->>PR: промпт на чанк
        CH->>L: N запросов
        CH->>CH: merge + dedupe
    end
    API->>TBL: build_table_driven_test_cases
    API->>TBL: remove_ai_table_row_cases
    API->>P: save pending + token
    API-->>UI: preview + token + processing
    U->>UI: Confirm OK
    UI->>API: POST /confirm-result
    API->>API: learning + feedback
    U->>API: GET /download-result
    API-->>U: Тест кейсы.<задача>.csv
```

### 8.2. Предоценка (happy path)

```mermaid
sequenceDiagram
    participant U as QA
    participant UI as requirements_assessment.html
    participant API as analyze / download
    participant L as Leopold Assessment

    U->>UI: Файл → parse-document
    UI->>API: document_text + task_name
    API->>L: analyze
    L-->>API: JSON analysis
    API-->>UI: preview_html + token
    U->>UI: Confirm
    U->>API: download?format=docx
    API-->>U: Предоценка и анализ требований.<задача>.docx
```

---

## 9. Модель данных

### 9.1. Pending (тест-кейсы) — `uploads/pending/<token>.json`

| Поле | Назначение |
|------|------------|
| `token`, `run_id` | Идентификаторы |
| `task_name`, `requirements_filename` | Имя скачиваемого файла |
| `prompt`, `project_id` | Вход генерации |
| `requirements_text`, `requirements_tables_meta` | Исходник |
| `test_cases` | Итоговый массив кейсов |
| `processing` | mode, chunks_*, warnings |
| `quality_*`, `selected_examples` | Метаданные промта |
| `confirmed` | Флаг после OK |

### 9.2. Pending (предоценка) — `uploads/pending/requirements_assessment/<token>.json`

| Поле | Назначение |
|------|------------|
| `task_name` | Имя отчёта |
| `document_text`, `language` | Вход |
| `analysis`, `analysis_raw` | Результат |
| `confirmed`, `confirmed_at` | Статус |

### 9.3. Персистентные JSON (`data/`)

| Файл | Назначение |
|------|------------|
| `learning_examples.json` | Few-shot примеры |
| `anti_examples.json` | Антипримеры |
| `feedback.json` | История OK/Not OK |
| `project_contexts.json` | Контекст проекта |
| `prompts.json`, `templates_library.json` | Библиотеки UI |
| `learning_report.json` | Отчёт continual learning |

### 9.4. Формат CSV (выход тест-кейсов)

| Колонка | Описание |
|---------|----------|
| Name | Название кейса (короткое) |
| Status | Обычно `Approved` |
| Step | Шаг(и); многострочные через `\n` в одной ячейке |
| Expected Result | Ожидаемый результат |

Первая строка с Name + Status = начало кейса; следующие строки с пустым Name = доп. шаги того же кейса.

---

## 10. API (полный каталог)

### 10.1. Тест-кейсы

| Метод | Путь | Тело / параметры | Ответ |
|-------|------|------------------|-------|
| GET | `/process-ui` | — | HTML |
| POST | `/process` | `requirements_file`, `templates_file`, `prompt`, `project_id`, `task_name` | `token`, `preview_*`, `processing`, `download_filename` |
| POST | `/confirm-result/<token>` | `{rating, comment, project_id}` | `{success, learning_report}` |
| POST | `/reject-result/<token>` | `{comment, rating, project_id}` | `{success}` |
| GET | `/download-result/<token>` | — | CSV attachment |
| POST | `/extract-text` | `file` | `{text, source_format}` |

### 10.2. Предоценка

| Метод | Путь | Ответ |
|-------|------|-------|
| GET | `/requirements-assessment` | HTML |
| POST | `/requirements-assessment/parse-document` | `{text, char_count, source_format}` |
| POST | `/requirements-assessment/analyze` | `{token, analysis, preview_html, task_name}` |
| POST | `/requirements-assessment/confirm/<token>` | `{success}` |
| POST | `/requirements-assessment/reject/<token>` | `{success}` |
| GET | `/requirements-assessment/download/<token>?format=` | txt/docx/pdf/json |

### 10.3. Общие

| Метод | Путь |
|-------|------|
| GET | `/health` |
| GET/POST | `/get-prompts`, `/save-prompt`, `/delete-prompt/<id>` |
| GET/POST | `/get-templates`, `/save-template`, `/delete-template/<id>` |
| GET/POST | `/get-learning-examples`, `/save-learning-example` |
| GET | `/learning-report`, `/get-anti-examples`, `/get-feedback` |
| POST | `/run-learning-cycle` |
| GET/POST | `/get-project-contexts`, `/save-project-context` |
| GET | `/login`, `/register` |
| POST | `/api/register` |

---

## 11. Конфигурация

| Переменная | Обязательность | Назначение |
|------------|----------------|------------|
| `LEOPOLD_TOKEN` | **Да** | Bearer Leopold |
| `LEOPOLD_API_URL` | Нет | URL chat API |
| `CHUNKING_ENABLED` | Нет | `0` — отключить чанкинг |
| `CHUNK_SINGLE_MAX` | Нет | Порог single/chunked (12000) |
| `CHUNK_TARGET_CHARS` | Нет | Размер чанка (10000) |
| `CHUNK_MAX_COUNT_CAP` | Нет | Лимит чанков (40) |
| `PORT` | Нет | Порт Flask (5000) |
| `REGISTRATION_SERVICE_URL` | Нет | Внешняя регистрация |

---

## 12. Обработка ошибок

Единый формат (`api_error_response`):

```json
{
  "success": false,
  "error_code": "PROCESS_ERROR",
  "message": "…",
  "run_id": "abc123",
  "details": {}
}
```

| error_code | Типичная причина |
|------------|------------------|
| `CONFIG_ERROR` | Нет `LEOPOLD_TOKEN` |
| `VALIDATION_ERROR` | Пустой вход |
| `RESULT_NOT_FOUND` | Неверный/истёкший token |
| `PROCESS_ERROR` | Ошибка Leopold/парсера |
| `ASSESSMENT_ERROR` | Ошибка предоценки |

---

## 13. Реализация по фичам (детализация)

### 13.1. Чанкинг (FR-TC-13, FR-TC-14)

| Режим | Условие | Поведение |
|-------|---------|-----------|
| `single` | проза ≤ `CHUNK_SINGLE_MAX` | 1 запрос Leopold |
| `chunked` | проза > порога | N запросов, merge, dedupe |
| `chunked_strict` | очень большой документ | жёсткая нарезка |
| `blocked` | > `CHUNK_HARD_MAX` | ошибка «разбейте ТЗ» |

Таблицы **не** входят в прозу чанков (`strip_table_blocks`); table-driven строится локально.

### 13.2. Table-driven (FR-TC-11, FR-TC-12)

- Таблицы сценариев (колонки «Действующие лица», «Шаги сценария») **пропускаются**.
- Матрицы требований → 1 Name на таблицу, 1 Step на строку.
- Name = короткий caption (`infer_table_caption`).

### 13.3. Парсинг CSV Leopold (FR-TC-06)

- Гибкий парсер `parse_csv_line_flexible`.
- Repair: `csv_row_repair` — кавычки, смещение Step/Expected при `."",`.
- Golden tests: `tests/test_csv_parser_golden.py`, `test_csv_row_repair.py`.

### 13.4. Learning (FR-LRN-*)

- Confirm → `add_learning_example` (до 30 лучших, рейтинг).
- Reject → `add_anti_example` + детекция паттернов ошибок.
- Следующий `/process` → `find_similar_examples` + `build_anti_examples_block`.

### 13.5. Имена файлов (FR-TC-05, FR-RA-08)

- `resolve_task_name(explicit, filename)`.
- `Тест кейсы.<задача>.csv` / `Предоценка и анализ требований.<задача>.<ext>`.

---

## 14. Roadmap (не входит в текущий регресс как реализованное)

| Фича | Документ |
|------|----------|
| **Coverage Audit Agent** (покрытие кейсов vs ТЗ) | `IMPLEMENTATION_PLAN.md` блок E |
| Async jobs, очередь задач | `ASYNC_JOBS_ARCHITECTURE.md` |
| UI прогресс по чанкам | `CHUNKING_DESIGN.md` §9 |
| Прямой API импорт в Jira | — |
| Серверная авторизация / SSO | — |
| Вкладка «Тестирование API» | заглушка в nav |

---

## 15. Матрица трассировки: требование → тест-кейсы

Используйте ID из `tests/FULL_REGRESSION.md` + дополнения **HLD-*** ниже.

### 15.1. Легенда типов тестов

| Тип | Описание |
|-----|----------|
| **MAN** | Ручной регресс (`FULL_REGRESSION.md`) |
| **AUTO** | pytest |
| **E2E-L** | E2E с реальным Leopold (медленно, пилот) |

### 15.2. Инфраструктура

| FR / NFR | Тест-кейсы MAN | AUTO |
|----------|----------------|------|
| FR-INF-01 | INF-01, INF-02 | `test_health_smoke` |
| FR-INF-03 | ERR-00..ERR-05 | `test_api_error_contract` |
| NFR-02 | CHK-01..CHK-06 (см. §15.8) | `test_chunk_*` |
| NFR-04 | NFR-03 | — |

### 15.3. Навигация и Auth

| FR | Тест-кейсы MAN |
|----|----------------|
| FR-INF-04 | NAV-01..NAV-05 |
| FR-INF-05, FR-INF-06 | AUTH-01..AUTH-33 |

### 15.4. Модуль тест-кейсов

| FR | Тест-кейсы MAN | AUTO |
|----|----------------|------|
| FR-TC-01..05 | TC-01, TC-03..TC-06, TC-24 | — |
| FR-TC-05, FR-TC-10 | **HLD-TC-01**, **HLD-TC-02** | `test_download_names` |
| FR-TC-06 | TC-02, TC-03, LEO-01 | `test_process_and_download_smoke` |
| FR-TC-07..09 | TC-11..TC-15, TC-20, TC-21 | `test_confirm_and_reject_smoke` |
| FR-TC-10 | TC-12, TC-22, CSV-03 | — |
| FR-TC-11..12 | TC-03, CSV-04 | `test_table_engine` |
| FR-TC-13..14 | **CHK-01..CHK-06** | `test_chunk_planner`, `test_chunk_processor`, `test_chunk_merge` |
| FR-TC-15 | **HLD-TC-03** | `test_text_sections`, `test_chunk_merge` |
| FR-TC-16 | TC-07, TC-08 | — |
| FR-TC-17 | DOC-10 | — |
| FR-LRN-06 | TC-25 | — |

### 15.5. Предоценка

| FR | Тест-кейсы MAN | AUTO |
|----|----------------|------|
| FR-RA-01 | RA-10..RA-16, DOC-01..06 | `test_doc_legacy_reader` |
| FR-RA-02..03 | RA-17..RA-19 | — |
| FR-RA-04..06 | RA-20..RA-27, RA-30..32 | `test_assessment_report` |
| FR-RA-07..08 | RA-33..36, **HLD-RA-01** | `test_download_names` |
| FR-RA-09 | RA-22 | — |

### 15.6. Learning и библиотеки

| FR | Тест-кейсы MAN |
|----|----------------|
| FR-LRN-01..03 | LRN-01, LRN-02, TC-12, TC-13 |
| FR-LRN-04..07 | LRN-10, LRN-11, LRN-30, LRN-31 |
| FR-LRN-08 | CTX-01..CTX-04 |
| FR-TC-03 | LIB-01..LIB-15 |

### 15.7. Парсинг и CSV

| FR | Тест-кейсы MAN | AUTO |
|----|----------------|------|
| FR-TC-06 | CSV-01..CSV-06, LEO-03 | `test_csv_parser_golden`, `test_csv_row_repair` |
| FR-TC-11 | CSV-04 | `test_table_engine` |
| — | DOC-02, DOC-15 | `test_text_sanitizer` |

### 15.8. Дополнительные тест-кейсы (добавить в регресс)

Рекомендуется дописать в `FULL_REGRESSION.md` или Test IT xlsx:

#### CHK — Чанкинг

| ID | Сценарий | FR |
|----|----------|-----|
| CHK-01 | Малое ТЗ → `processing.mode=single`, 1 чанк | FR-TC-13 |
| CHK-02 | Большое ТЗ → `mode=chunked`, `chunks_total>1` | FR-TC-13 |
| CHK-03 | Ответ содержит `chunks_ok` + `chunks_failed` при сбое чанка | FR-TC-14 |
| CHK-04 | `CHUNKING_ENABLED=0` → старый single-поведение | NFR-10 |
| CHK-05 | Table-driven кейсы есть при chunked + таблицы в ТЗ | FR-TC-11 |
| CHK-06 | `uploads/debug/<run_id>/chunk_plan.json` существует | FR-TC-16 |

#### HLD-TC — Имена и Name

| ID | Сценарий | FR |
|----|----------|-----|
| HLD-TC-01 | Поле «Название задачи» → CSV `Тест кейсы.CRM-123.csv` | FR-TC-05, FR-TC-10 |
| HLD-TC-02 | Пустое поле + файл `ТЗ.docx` → `Тест кейсы.ТЗ.csv` | FR-TC-05 |
| HLD-TC-03 | Name в CSV без `[Раздел N]` и без абзаца >100 симв. | FR-TC-15 |
| HLD-RA-01 | Предоценка DOCX → `Предоценка и анализ требований.<задача>.docx` | FR-RA-07, FR-RA-08 |

---

## 16. Покрытие автотестами pytest

| Модуль | Файл тестов | Покрываемые FR |
|--------|-------------|----------------|
| API smoke | `test_api_smoke.py` | FR-TC-06..10, FR-INF-01 |
| Error contract | `test_api_error_contract.py` | FR-INF-03 |
| CSV parse | `test_csv_parser_golden.py` | FR-TC-06 |
| CSV repair | `test_csv_row_repair.py` | FR-TC-06 |
| Table engine | `test_table_engine.py` | FR-TC-11 |
| Chunking | `test_chunk_planner.py`, `test_chunk_processor.py`, `test_chunk_merge.py` | FR-TC-13..15 |
| Text sections | `test_text_sections.py` | FR-TC-15 |
| Text sanitizer | `test_text_sanitizer.py` | FR-RA-01 |
| Doc legacy | `test_doc_legacy_reader.py` | FR-RA-01, FR-TC-01 |
| Assessment report | `test_assessment_report.py` | FR-RA-07 |
| Download names | `test_download_names.py` | FR-TC-05, FR-RA-08 |

**Команда полного автонабора:**

```bash
python -m pytest tests/ -q
```

---

## 17. Стратегия полного тест-покрытия

### 17.1. Пирамида

```
        ┌─────────────┐
        │  E2E-L (10%) │  RA-20, TC-03, CHK-02 — с Leopold
        ├─────────────┤
        │  MAN (60%)   │  FULL_REGRESSION.md — все FR Must/Should
        ├─────────────┤
        │  AUTO (30%)  │  pytest — парсер, чанки, API smoke
        └─────────────┘
```

### 17.2. Минимальный релизный прогон (Must)

1. INF-01, AUTO-01  
2. TC-03 + TC-12 + HLD-TC-01 (тест-кейсы E2E)  
3. RA-20 + RA-34 + HLD-RA-01 (предоценка E2E)  
4. CHK-02 (большой ТЗ)  
5. ERR-00, CSV-01..03  
6. LRN-01 (confirm обновляет learning)

### 17.3. Критерии приёмки продукта (DoD)

- Все FR с приоритетом **Must** имеют ≥1 MAN или AUTO тест.
- CSV импортируется в Zephyr без смещения колонок (`;`).
- Большой ТЗ обрабатывается без единого fatal 504 на весь документ.
- Подтверждённый результат скачивается с именем по задаче.
- `GET /health` → `status: ok`, `doc_reader.available` для `.doc`.

---

## 18. Риски и ограничения (для тест-дизайна)

| Риск | Влияние на тесты | Митигация в кейсах |
|------|------------------|-------------------|
| Недетерминизм Leopold | Разный текст Step | Проверять структуру CSV, не точный текст |
| Долгий `/process` | Таймаут UI | CHK с индикатором; roadmap async |
| Race на `data/*.json` | Дубли learning | NFR-08, стресс 2× confirm |
| Импорт Zephyr с `,` | Ложный FAIL | CSV-03: delimiter `;` |
| Смешение промптов TC/RA | RA-24 | Разные `leopold_api_*` debug prefix |

---

## 19. Связь документов

| Документ | Роль |
|----------|------|
| **HLD (этот файл)** | Требования, архитектура, матрица трассировки |
| `FULL_REGRESSION.md` | Детальные шаги MAN тест-кейсов |
| `QA_ASSISTANT_TEST_IT.xlsx` | Импорт в Test IT |
| `INTEGRATION_ARCHITECTURE.md` | Диаграммы интеграций |
| `CHUNKING_DESIGN.md` | Детали чанкинга |
| `ASYNC_JOBS_ARCHITECTURE.md` | Будущие FR-TC-18 |
| `changes/CHANGES_*.md` | История изменений |

---

## 20. Глоссарий

| Термин | Определение |
|--------|-------------|
| Table-driven | Кейсы из таблиц ТЗ без ИИ |
| Chunk / чанк | Фрагмент прозы ТЗ для отдельного запроса Leopold |
| Pending token | UUID временного результата до confirm |
| Few-shot | Примеры в промпте из `learning_examples.json` |
| Anti-example | Ошибки из `anti_examples.json` |
| Continual learning | Цикл dedup/cleanup примеров, не ML training |
| Zephyr Scale | TMS Jira, импорт CSV `;` |

---

*Документ составлен: 2026-06-17. При добавлении фич обновляйте §5 (FR), §15 (матрицу) и `tests/FULL_REGRESSION.md`.*
