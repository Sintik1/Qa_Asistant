# Интеграционная архитектура QA Assistant (TestSites)

**Версия:** 2026-06-17  
**Аудитория:** разработка, DevOps, QA-lead, архитекторы  
**Связанные документы:** `PROJECT_DOC.md`, `CHUNKING_DESIGN.md`, `ASYNC_JOBS_ARCHITECTURE.md`, `DOCKER_DEPLOYMENT.md`

---

## 1. Назначение системы

**QA Assistant** — веб-приложение на **Flask**, объединяющее два продукта в одном интерфейсе:

| Модуль | Назначение | Внешняя интеграция |
|--------|------------|-------------------|
| **Написание тест-кейсов** | Генерация CSV из ТЗ/ФД/HLD | Leopold API → CSV |
| **Предоценка требований** | Анализ качества ТЗ, оценка трудозатрат | Leopold API → JSON |

Единственный провайдер генеративного ИИ в продукте — **Leopold API** (модель `Qwen/Qwen2.5-72B-Instruct`). Yandex GPT / OpenAI / Anthropic в `.env` **не используются** в текущем коде генерации.

---

## 2. Общая схема интеграций

```mermaid
flowchart TB
    subgraph Client["Клиент"]
        Browser["Браузер (HTML/JS)"]
    end

    subgraph App["QA Assistant — Flask app.py"]
        UI["UI: index.html / requirements_assessment.html"]
        API["REST API"]
        Core["core/* — бизнес-логика"]
        Data["data/*.json — персистентность"]
        Uploads["uploads/ — runtime + debug"]
    end

    subgraph External["Внешние системы"]
        Leopold["Leopold API\nPOST /api/chat"]
        RegSvc["REGISTRATION_SERVICE_URL\n(опционально)"]
        Jira["Jira Zephyr Scale\n(импорт CSV — вне приложения)"]
        TestIT["Test IT\n(импорт XLSX — вне приложения)"]
    end

    subgraph Libraries["Библиотеки / локальные интеграции"]
        Docx["python-docx"]
        DocLegacy["sharepoint-to-text (.doc)"]
        PDF["pypdf"]
        Pandas["pandas / openpyxl"]
    end

    Browser --> UI
    UI --> API
    API --> Core
    Core --> Data
    Core --> Uploads
    Core --> Leopold
    API --> RegSvc
    Core --> Docx
    Core --> DocLegacy
    Core --> PDF
    Core --> Pandas
    Uploads -.->|CSV скачивание| Jira
    Uploads -.->|XLSX регресс| TestIT
```

---

## 3. Модули приложения и их связи

### 3.1. Слой представления (UI)

| Файл | Маршрут | Функция |
|------|---------|---------|
| `templates/login.html` | `GET /login` | Экран входа (MVP UI) |
| `templates/register.html` | `GET /register` | Регистрация |
| `templates/index.html` | `GET /process-ui` | Генерация тест-кейсов |
| `templates/requirements_assessment.html` | `GET /requirements-assessment` | Предоценка ТЗ |
| `templates/partials/app_nav.html` | — | Навигация между вкладками |

**Клиент ↔ сервер:** `fetch()` к JSON API; загрузка файлов через `multipart/form-data`.

---

### 3.2. Слой API (Flask — `app.py`)

#### Модуль «Написание тест-кейсов»

| Метод | Путь | Назначение |
|-------|------|------------|
| POST | `/process` | Загрузка документов → Leopold → preview + token |
| POST | `/confirm-result/<token>` | OK → learning + feedback + continual learning |
| POST | `/reject-result/<token>` | Not OK → anti-example + feedback |
| GET | `/download-result/<token>` | Скачать CSV (`;`, UTF-8 BOM) |
| POST | `/extract-text` | Извлечь текст из документа без генерации |

#### Модуль «Предоценка требований»

| Метод | Путь | Назначение |
|-------|------|------------|
| POST | `/requirements-assessment/parse-document` | Файл → текст в форму |
| POST | `/requirements-assessment/analyze` | Текст → Leopold → preview + token |
| POST | `/requirements-assessment/confirm/<token>` | Подтверждение + правки анализа |
| POST | `/requirements-assessment/reject/<token>` | Отмена |
| GET | `/requirements-assessment/download/<token>?format=` | TXT / DOCX / PDF / JSON |

#### Общие / обучение / администрирование

| Метод | Путь | Назначение |
|-------|------|------------|
| GET | `/health` | Healthcheck (Docker/K8s) |
| POST | `/api/register` | Регистрация (прокси или mock) |
| GET/POST | `/get-prompts`, `/save-prompt`, `/delete-prompt/<id>` | CRUD промтов |
| GET/POST | `/get-templates`, `/save-template`, `/delete-template/<id>` | CRUD шаблонов |
| GET/POST | `/get-learning-examples`, `/save-learning-example` | Few-shot примеры |
| GET | `/learning-report` | Отчёт continual learning |
| POST | `/run-learning-cycle` | Ручной запуск цикла обучения |
| GET | `/get-project-contexts`, `/save-project-context` | Контекст проекта |
| GET | `/get-anti-examples`, `/get-feedback` | Диагностика качества |

---

## 4. Поток «Написание тест-кейсов» (детально)

```mermaid
sequenceDiagram
    participant U as Пользователь
    participant F as Flask /process
    participant DL as document_loader
    participant PB as prompt_builder
    participant CP as chunk_processor
    participant L as Leopold API
    participant PE as parse_engine
    participant TE as table_engine
    participant CW as csv_writer
    participant P as uploads/pending

    U->>F: POST requirements_file + prompt + project_id
    F->>DL: extract_text_and_tables_from_word()
    DL-->>F: requirements_text + tables_meta
    F->>F: build_chunk_plan(prose_text)
    alt mode = single
        F->>PB: build_smart_prompt_engine()
        F->>L: call_leopold_api(full_prompt)
        L-->>F: CSV text
        F->>PE: parse_ai_response_to_test_cases()
    else mode = chunked
        F->>CP: generate_test_cases_chunked()
        loop каждый чанк
            CP->>PB: build_smart_prompt (chunk_light)
            CP->>L: call_leopold_api(chunk_prompt)
            L-->>CP: CSV fragment
            CP->>PE: parse...
        end
        CP->>CP: merge_chunk_test_cases + dedupe
    end
    F->>TE: build_table_driven_test_cases(tables_meta)
    F->>TE: remove_ai_table_row_cases()
    F->>F: table_driven + AI cases
    F->>CW: generate_csv()
    F->>P: save token.json
    F-->>U: preview_test_cases + token + processing
    U->>F: POST confirm-result
    U->>F: GET download-result → CSV
```

### 4.1. Извлечение документов

**Модуль:** `core/document_loader.py`

| Формат | Библиотека | Модуль |
|--------|------------|--------|
| `.docx` | python-docx | `core/doc_reader.py` |
| `.doc` | sharepoint-to-text | `core/doc_legacy_reader.py` |
| `.pdf` | pypdf | `document_loader.py` |
| `.md`, `.txt` | stdlib | `document_loader.py` |

**Очистка:** `core/text_sanitizer.py` → `clean_text_for_api()` в `app.py` (мусор Word, CJK, поля `{ method . ... }`).

**Таблицы:** извлекаются с маркерами `TABLE_BLOCK_BEGIN_N` … `TABLE_BLOCK_END_N` и метаданными (`table_number`, `headers`, `title`, `section_title`).

---

### 4.2. Чанкинг больших ТЗ

**Модули:** `core/chunk_config.py`, `chunk_planner.py`, `chunk_processor.py`, `chunk_merge.py`, `text_sections.py`

| Режим | Условие | Поведение |
|-------|---------|-----------|
| `single` | проза ≤ 12 000 симв. | один запрос Leopold |
| `chunked` | 12k – 120k | нарезка + N запросов |
| `chunked_strict` | > 120k | то же + предупреждения |
| `blocked` | > 500k | ошибка «разбейте документ» |

**Env:** `CHUNKING_ENABLED=0` — откат к одному запросу.

**Table-driven без ИИ:** табличные строки → кейсы локально (`table_engine`), в Leopold уходит только проза без `TABLE_BLOCK_*`.

---

### 4.3. Prompt Generation Engine

**Модуль:** `core/prompt_builder.py` + функции в `app.py`

Состав итогового промпта:

1. **Quality checker** — `quality_check_input()` → score, issues, recommendations  
2. **Project context** — `data/project_contexts.json`  
3. **Few-shot** — retrieval из `data/learning_examples.json` (cosine similarity по токенам)  
4. **Anti-examples** — `data/anti_examples.json`  
5. **Инструкция CSV** — строгий формат для Leopold  
6. **Chunk context** — метаданные фрагмента (режим `chunk_light` — урезанный few-shot)

---

### 4.4. Leopold API (тест-кейсы)

**Модуль:** `integrations/leopold_client.py`  
**Конфиг:** `integrations/leopold_config.py`

```
POST {LEOPOLD_API_URL}
Authorization: Bearer {LEOPOLD_TOKEN}
Content-Type: application/json

{
  "uuid": "...",
  "chat": {
    "model": "Qwen/Qwen2.5-72B-Instruct",
    "contents": [{ "type": "text", "text": "<prompt>", ... }],
    "systemPrompt": "<CSV rules>",
    ...
  }
}
```

**Ответ:** текст CSV в теле ответа Leopold.

**Debug-артефакты** (`uploads/`):
- `leopold_api_request.json`
- `leopold_api_response.json`
- `last_ai_response.txt`
- `uploads/debug/<run_id>/` — per-run копии

**Повторы:** retry с backoff при сетевых ошибках (внутри клиента).

---

### 4.5. Парсинг и постобработка CSV

**Модуль:** `core/parse_engine.py`

- Парсинг fenced ` ```csv ` блоков и «голого» CSV  
- **`core/csv_row_repair.py`** — восстановление колонок при формате Leopold `Name,,Проверить, что …`  
- Fallback: `get_fallback_test_cases()` при полном провале парсинга  

**Модуль:** `core/table_engine.py`

- `build_table_driven_test_cases()` — строка таблицы → Step  
- `is_scenario_layout_table()` — пропуск сценарных/диаграммных таблиц  
- `remove_ai_table_row_cases()` — антидубли с ответом ИИ  
- `consolidate_table_test_cases()` — склейка по таблице  

**Модуль:** `core/chunk_merge.py`

- `merge_chunk_test_cases()` — склейка чанков  
- `apply_section_prefix()` — `[Раздел]` в Name  
- `dedupe_test_cases()` — дедуп по Name+Step+Expected  

---

### 4.6. Экспорт CSV

**Модуль:** `core/csv_writer.py`

| Параметр | Значение |
|----------|----------|
| Разделитель | `;` (точка с запятой) |
| Кодировка | UTF-8 с BOM |
| Формат шагов | Zephyr step-by-step: первая строка — Name+Status; далее пустые Name/Status |

**Импорт в Jira Zephyr:** выполняется **пользователем** вне приложения; в мастере импорта указать delimiter **`;`**.

---

## 5. Поток «Предоценка требований»

```mermaid
sequenceDiagram
    participant U as Пользователь
    participant F as Flask
    participant DL as document_loader
    participant LA as leopold_assessment_client
    participant L as Leopold API
    participant AR as assessment_report
    participant P as uploads/pending/requirements_assessment

    U->>F: POST parse-document (file)
    F->>DL: extract_text_from_word_document()
    DL-->>U: text в форму (sessionStorage черновик)

    U->>F: POST analyze (text, language)
    F->>LA: call_leopold_assessment_api()
    LA->>L: JSON system prompt + document
    L-->>LA: JSON analysis
    F->>F: parse JSON / markdown fallback
    F->>P: pending token
    F-->>U: HTML preview + token

    U->>F: POST confirm/<token>
    U->>F: GET download/<token>?format=docx|pdf|txt|json
    F->>AR: generate_*_report()
```

**Модуль:** `integrations/leopold_assessment_client.py` — **независим** от `leopold_client.py` (отдельный system prompt, JSON-схема).

**Модуль:** `core/requirements_assessment.py` — парсинг ответа, альтернативные формулировки времени («Начальная оценка», «Запас 30%»).

**Модуль:** `core/assessment_report.py` — генерация TXT/DOCX/PDF/JSON.

---

## 6. Continual Learning (feedback loop)

> Это **не дообучение модели**, а улучшение промптов через retrieval.

```mermaid
flowchart LR
    OK["Confirm OK"] --> LE["learning_examples.json"]
    NOK["Reject Not OK"] --> AE["anti_examples.json"]
    OK --> FB["feedback.json"]
    NOK --> FB
    LE --> PB["prompt_builder\nfew-shot"]
    AE --> PB
    FB --> CL["run_continual_learning_cycle"]
    CL --> LR["learning_report.json"]
    CL --> PC["project_contexts.json"]
```

| Файл | Содержимое |
|------|------------|
| `data/learning_examples.json` | Удачные генерации + rating + usage_count |
| `data/anti_examples.json` | Отклонённые + detected_issues |
| `data/feedback.json` | Комментарии и оценки пользователей |
| `data/project_contexts.json` | Стиль проекта, технологии, avg_steps |
| `data/learning_report.json` | Dedup, рекомендации, статистика цикла |

---

## 7. Регистрация пользователей (MVP)

**Маршрут:** `POST /api/register`

| Режим | Условие | Поведение |
|-------|---------|-----------|
| Прокси | `REGISTRATION_SERVICE_URL` задан | POST проксируется во внешний микросервис |
| Mock | URL не задан | Успешный ответ без реальной БД пользователей |

**Аутентификация сессий:** в текущем MVP **не реализована** — login/register UI для демонстрации.

---

## 8. Хранилища данных

### 8.1. Персистентные (`data/`)

| Файл | Назначение |
|------|------------|
| `prompts.json` | Сохранённые промты |
| `templates_library.json` | Пользовательские шаблоны |
| `learning_examples.json` | Few-shot |
| `anti_examples.json` | Anti-examples |
| `feedback.json` | Обратная связь |
| `project_contexts.json` | Контексты проектов |
| `learning_report.json` | Отчёт learning cycle |

### 8.2. Runtime (`uploads/`)

| Путь | Назначение |
|------|------------|
| `uploads/pending/<token>.json` | Результат тест-кейсов до confirm |
| `uploads/pending/requirements_assessment/<token>.json` | Результат предоценки |
| `uploads/debug/<run_id>/` | Артефакты прогона |
| `uploads/last_ai_response.txt` | Последний ответ Leopold |
| `uploads/last_processed_test_cases.csv` | Последний финальный CSV |

**Docker:** volume на `uploads/` и `data/` для сохранения между перезапусками.

---

## 9. Переменные окружения

| Переменная | Обязательность | Назначение |
|------------|----------------|------------|
| `LEOPOLD_TOKEN` | **Да** | Bearer-токен Leopold API |
| `LEOPOLD_API_URL` | Нет | URL чата (default: `https://ai/api/chat`) |
| `CHUNKING_ENABLED` | Нет | `0` — отключить чанкинг |
| `CHUNK_SINGLE_MAX` | Нет | Порог single/chunked (default 12000) |
| `CHUNK_TARGET_CHARS` | Нет | Размер чанка (default 10000) |
| `CHUNK_MAX_COUNT_CAP` | Нет | Лимит чанков (default 40) |
| `REGISTRATION_SERVICE_URL` | Нет | URL сервиса регистрации |
| `PORT` | Нет | Порт Flask (default 5000) |

---

## 10. Зависимости Python (интеграционный срез)

| Пакет | Интеграция |
|-------|------------|
| `Flask` | HTTP-сервер |
| `requests` | Leopold API, прокси регистрации |
| `python-docx` | DOCX |
| `sharepoint-to-text` | DOC |
| `pypdf` | PDF |
| `pandas`, `openpyxl` | CSV/XLSX утилиты |
| `fpdf2` | PDF-отчёты предоценки |
| `python-dotenv` | `.env` |

---

## 11. Точки расширения (roadmap)

| Направление | Статус |
|-------------|--------|
| Асинхронные job (web + worker, PostgreSQL) | Запланировано — `ASYNC_JOBS_ARCHITECTURE.md` |
| Очередь RabbitMQ + outbox (масштаб) | Фаза 5 — `ASYNC_JOBS_ARCHITECTURE.md` §7.2 |
| OAuth / SSO | Не реализовано |
| Прямой API-импорт в Jira/Zephyr | Не реализовано (ручной CSV) |
| Чанкинг для предоценки | Не реализовано |
| UI-блок `processing` по чанкам | Частично (только JSON) |

---

## 12. Карта файлов по интеграциям

```
integrations/
  leopold_config.py          ← общий URL + TOKEN
  leopold_client.py          ← тест-кейсы → CSV
  leopold_assessment_client.py ← предоценка → JSON

core/
  document_loader.py         ← файлы → текст
  doc_reader.py / doc_legacy_reader.py
  text_sanitizer.py
  prompt_builder.py          ← smart prompt
  chunk_*.py / text_sections.py
  parse_engine.py + csv_row_repair.py
  table_engine.py
  csv_writer.py              ← экспорт CSV
  requirements_assessment.py
  assessment_report.py

app.py                       ← все HTTP-маршруты
data/*.json                  ← персистентность
uploads/                     ← pending + debug
```

---

*Документ актуален на 2026-06-17. При изменении API Leopold или добавлении новых интеграций обновляйте этот файл и `changes/CHANGES_*.md`.*
