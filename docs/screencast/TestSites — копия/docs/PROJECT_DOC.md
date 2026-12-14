# Документация проекта TestSites

## 1) Кратко: что делает проект
`TestSites` — веб-приложение на **Flask**, которое генерирует **тест-кейсы для QA** из требований/документов (`.docx/.doc`) с последующим преобразованием результата в **CSV** формата:

`Name,Status,Step,Expected Result`

Генерация выполняется **только через Leopold API**  без других провайдеров.

Пользовательский поток:
1) загрузка `requirements_file` и опционально `templates_file`;
2) отправка промта;
3) показ предпросмотра;
4) подтверждение пользователем **OK** (сохранение как example для “обучения”) или **Not OK** (сохранение как anti-example).

## 2) Что считается “обучением”
В проекте “обучение” реализовано как **feedback loop + retrieval/prompt engineering**, а не как дообучение нейросети весов.

После каждого результата:
- **OK** → сохраняем удачные кейсы в `learning_examples.json`;
- **Not OK** → сохраняем плохие кейсы в `anti_examples.json` + фиксируем комментарий/оценку в `feedback.json`.

Далее при следующей генерации сервер:
- подбирает похожие примеры из `learning_examples.json` (few-shot),
- подмешивает контекст проекта (`project_contexts.json`),
- добавляет типичные ошибки из `anti_examples.json` (anti-examples),
- формирует строгую инструкцию для CSV.

## 3) Важные файлы (хранилища знаний)
- `learning_examples.json` — удачные примеры (history примеров + рейтинг + success_rate + usage_count).
- `anti_examples.json` — отклонённые примеры и выявленные типовые проблемы.
- `feedback.json` — пользовательские комментарии и оценки (OK/Not OK/comment).
- `project_contexts.json` — контекст проекта (предпочтительный стиль, технологии, распределение приоритетов, avg_steps).
- `learning_report.json` — отчёт continual learning цикла (cleanup/dedup/recommendations).
- `templates_library.json` — CRUD библиотека пользовательских шаблонов промта.
- `uploads/` — загруженные документы (исходники удаляются после обработки), а также debug логи:
  - `leopold_api_request.json`, `leopold_api_response.json`, `last_error.txt` и т.п.
  - `uploads/pending/` — временные результаты до подтверждения пользователем.

## 4) Компоненты системы и где живут в коде

### 4.1) Веб-сервер Flask
Основной файл: `app.py`.

Ключевые эндпоинты:
- `POST /process` — принять документы + собрать промт + вызвать Leopold + вернуть предпросмотр и `token`.
- `POST /confirm-result/<token>` — пользователь OK: сохранить пример в обучение + сохранить feedback + (запустить continual learning цикл).
- `POST /reject-result/<token>` — пользователь Not OK: сохранить anti-example + feedback + (запустить continual learning цикл).
- `GET /download-result/<token>` — скачать итоговый CSV.
- `GET /health` — healthcheck для Docker.

### 4.2) Извлечение текста из документов
Модули: `core/document_loader.py`, `core/doc_reader.py`, `core/doc_legacy_reader.py`.

- **DOCX** — `python-docx` (`core/doc_reader.py`).
- **DOC** (legacy) — `sharepoint-to-text` (`import sharepoint2text`), без LibreOffice.
- **PDF** — `pypdf`; **MD/TXT** — чтение с автоопределением кодировки.

Проверка доступности `.doc`: `GET /health` → поле `doc_reader.available`.

Извлечение делается:
- по исходному порядку элементов документа (абзацы + таблицы),
- с “разбиением на разделы” (чтобы в промте были отдельные абзац-блоки),
- таблицы извлекаются со структурными маркерами и метаданными.

### 4.3) Prompt Generation Engine
Собирается “умный промт” из блоков:
- quality checker: `quality_check_input(...)`;
- project context: `project_contexts.json` через `get_or_create_project_context(...)`;
- few-shot smart example selection:
  - поиск похожих примеров `find_similar_examples(...)`;
  - взвешивание `weighted_example_score(...)` и выбор `select_weighted_examples(...)`;
  - ограничение размера few-shot (чтобы не ловить 504).
- anti-examples: `build_anti_examples_block(...)`;
- generation instruction: строгие правила CSV + правило обработки таблиц.

### 4.4) CSV parsing & validation
Результат Leopold парсится в структурированные тест-кейсы:
- `parse_ai_response_to_test_cases(...)`;
- дополнительно действует механика корректного отображения:
  - табличные требования могут генерироваться “таблица → шаги таблицы” в нужном формате.

### 4.5) Таблицы в требованиях
Цель: чтобы таблица превращалась в **один тест-кейс**, где каждая строка таблицы — отдельный Step.

Технически используется:
- извлечение таблицы в структурированном формате + мета,
- build-код “table-driven” шагов,
- фильтрация дубликатов, если ИИ вернул лишние табличные кейсы.

## 5) FAQ / Ограничения
- “Обучение” улучшает качество через промпт + retrieval, а не через дообучение модели.
- Плохое/слишком длинное содержимое документа повышает шанс форматных ошибок или 504.
- При 504 используется чанкование документа на части и повтор генерации.

---

## 2) Карта соответствия вашей схеме (ШАГ 1–9)

Ниже — сопоставление блоков схемы со “что именно в проекте делает”.

### ШАГ 1: Пользователь делает запрос (Prompt + Docs)
- UI: `templates/index.html` (форма + загрузка файлов).
- Backend: `POST /process` получает:
  - `prompt` из поля формы,
  - `requirements_file`,
  - `templates_file`.

### ШАГ 2: Разветвление на две параллельные ветки
#### Левая ветка: Project Context
- Данные контекста: `project_contexts.json`.
- Логика:
  - `get_or_create_project_context(project_id, ...)`
  - подстановка в промпт: `build_project_context_block(...)`.

#### Правая ветка: Quality Checker
- Логика:
  - `quality_check_input(prompt, requirements_text, templates_text)`
  - сохраняется в `quality_score`, issues/recommendations и добавляется в промпт.

### ШАГ 3: PROMPT GENERATION ENGINE
Собирается в `build_smart_prompt_engine(...)`.

Подэтап 1: Smart Example Selector
- Retrieval: `find_similar_examples(...)` (TF токены + cosine similarity).
- Ограничение по проекту: фильтр `project_id` внутри few-shot.

Подэтап 2: Weighted Examples
- Вес: `weighted_example_score(...)`.
- Выбор топ-примеров: `select_weighted_examples(...)` + ограничение размера.

Подэтап 3: Anti-Examples
- Источник: `anti_examples.json`.
- Инжект в промпт: `build_anti_examples_block(...)`.

Подэтап 4: Project Context Injector
- Инжект: `build_project_context_block(project_context)`.

### ШАГ 4: Leopold API (Отправка в ИИ)
- Вызов: `call_leopold_api(prompt)` внутри `call_ai_api(...)`.
- Правила CSV: задаются в system prompt Leopold (заголовок, запрет “вне CSV”, правило таблиц).

### ШАГ 5: CSV Parsing & Validation
- Парсинг: `parse_ai_response_to_test_cases(...)`.
- CSV → структура: Name/Status/Step/Expected Result.
- Fallback: `get_fallback_test_cases()` при проблемах.

### ШАГ 6: User Review & Feedback
- Frontend модалка: OK / Not OK / comment + rating в `templates/index.html`.
- Backend:
  - `POST /confirm-result/<token>` — сохраняет feedback и example;
  - `POST /reject-result/<token>` — сохраняет feedback и anti-example.

### ШАГ 7a: OK → example в learning_examples.json + скачивание CSV
- Endpoint: `POST /confirm-result/<token>` и затем `GET /download-result/<token>`.
- Сохранение example: `add_learning_example(...)`.

### ШАГ 7b: Not OK → anti-example
- Endpoint: `POST /reject-result/<token>`.
- Сохранение anti-example: `add_anti_example(...)`.

### ШАГ 8: Learning Data Repository
- learning_examples.json / anti_examples.json / feedback.json / project_contexts.json.
- Плюс отчёт: `learning_report.json`.

### ШАГ 9: Continual Learning Engine
- Логика “cleanup/dedup/report/recommendations”:
  - `run_continual_learning_cycle(trigger=...)`.
- Отчёт сохраняется в `learning_report.json`.

