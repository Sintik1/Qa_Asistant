# Backend Documentation — QA Assistant (ДЗ: БД, Supabase, API)

Документ — **артефакт сдачи** домашнего задания «Развертывание Backend и интеграция с Frontend» и живой журнал backend-разработки.

Репозиторий: https://github.com/Sintik1/Qa_Asistant  
Оформление сдачи: [#33](https://github.com/Sintik1/Qa_Asistant/issues/33) · Сводный QA: [`docs/FULL_QA_REPORT.md`](docs/FULL_QA_REPORT.md)

**Инфраструктура:** **Supabase (BaaS)** ([#21](https://github.com/Sintik1/Qa_Asistant/issues/21)) + **Flask** (upload / generate / AI) + **React** (Supabase Auth Client + Flask API). Self-hosted Postgres/VPS — отклонён (см. §2.0).

### Итог сдачи (шаги 1–9)

| Шаг | Результат |
|-----|-----------|
| 1 | Схема **Variant B** (6 таблиц) + миграция `supabase/migrations/20260928143000_init_variant_b.sql` |
| 2 | Выбран **Supabase**; обоснование в §2.0 |
| 3 | Cloud project `revyywfeeqdmlgrbakpj`: таблицы, RLS, Storage buckets |
| 4 | Hybrid API **C**: Flask CRUD+generate + PostgREST |
| 5 | Supabase Auth, JWT middleware, RLS, CORS, секреты в `.env` |
| 6 | Frontend на реальном API (без mock generation) |
| 7 | Единый error JSON, JSON-логи, AI-анализ логов |
| 8 | Full QA PASS — см. `docs/FULL_QA_REPORT.md` |
| 9 | Этот документ + обновлённый [`README.md`](README.md) |

---

## Содержание

1. [Описание архитектуры](#1-описание-архитектуры)
2. [Инструкции по развертыванию](#2-инструкции-по-развертыванию)
3. [Описание API endpoints](#3-описание-api-endpoints)
4. [Примеры запросов](#4-примеры-запросов)
5. [Процесс разработки с AI](#5-процесс-разработки-с-ai)
6. [Журнал шагов ДЗ](#6-журнал-шагов-дз)

---

## 1. Описание архитектуры

### 1.1. Контекст продукта

QA Assistant: загрузка документов требований → structure-aware parse (leaf sections) → индекс RAG (pgvector) → вызов ИИ (Leopold / Qwen) → CSV / табличные тест-кейсы; опционально chat по требованиям.

### 1.2. Целевая схема (после выполнения ДЗ + RAG)

```text
┌─────────────┐     JWT (Supabase Auth)      ┌──────────────────┐
│  React UI   │◄────────────────────────────►│  Supabase        │
│ Home/Chat   │     PostgREST / Client       │  Auth+Postgres   │
└──────┬──────┘                              │  + Storage + RLS │
       │                                      │  + pgvector      │
       │ HTTP (upload/generate/chat)          └────────▲─────────┘
       ▼                                                │
┌─────────────┐   SQL / Storage / match_* RPC          │
│ Flask API   │─────────────────────────────────────────┘
│ + RagService│────► Leopold/Ollama chat + embeddings
└─────────────┘
```

**RAG tables (durable, ≠ `generation_chunks`):** `document_chunks`, `case_chunks` (vector 768); RPC `match_document_chunks`, `match_case_chunks`. Миграция: `supabase/migrations/20261003213000_rag_chunks_pgvector.sql`.

### 1.3. Слои приложения (Flask)

| Слой | Ответственность |
|------|-----------------|
| HTTP (routes) | Тонкие handlers, DTO, коды ошибок по ТЗ |
| Application | Use cases: upload, generate, persist run |
| Domain | Правила валидации кейсов, статусы прогона |
| Infrastructure | Supabase client, Storage, Repository, UoW |

### 1.4. Требования к данным (из ТЗ)

| Источник в ТЗ | Что хранить | Приоритет |
|---------------|-------------|-----------|
| Upload PDF/DOCX/DOC/MD ≤100 МБ | метаданные файла + файл в Storage | MUST |
| Extract + chunking | факт извлечения, параметры чанка | MUST / SHOULD |
| Generation + AI debug | прогон, статусы, debug request/response | MUST |
| CSV Name/Status/Step/Expected Result | результат для скачивания и CRUD | MUST |
| API token + chunk settings | настройки пользователя / env | MUST |
| История загрузок | список документов + статус + ссылка на результат | NICE |
| Повторная генерация | тот же document, новый run с другими chunk params | SHOULD |
| DOCX export | опциональный артефакт экспорта | SHOULD |

**Инварианты:** файлы не в git; секреты не в plaintext в репо; RLS по `user_id = auth.uid()`; бинарники — Supabase Storage, в таблицах — пути.

### 1.5. Варианты схем (шаг 1 — выбор пользователя)

> **Gate (закрыт):** выбран **вариант B**. SQL + миграция: `supabase/migrations/20260928143000_init_variant_b.sql`. Issue [#20](https://github.com/Sintik1/Qa_Asistant/issues/20).

#### Вариант A — Minimal MVP (быстрый CRUD для ДЗ)

**Таблицы (4):** `profiles`, `documents`, `generation_runs`, `test_cases`

```text
auth.users 1──1 profiles
profiles   1──N documents
documents  1──N generation_runs
generation_runs 1──N test_cases
```

| Таблица | Ключевые поля |
|---------|----------------|
| `profiles` | `id` PK→auth.users, `display_name`, `created_at` |
| `documents` | `id`, `user_id`, `original_filename`, `mime_type`, `size_bytes`, `storage_path`, `status`, `created_at` |
| `generation_runs` | `id`, `user_id`, `document_id`, `status`, `chunk_size`, `chunk_overlap`, `chunk_method`, `error_message`, `result_csv_path`, `started_at`, `finished_at` |
| `test_cases` | `id`, `run_id`, `user_id`, `name`, `status`, `step`, `expected_result`, `sort_order` |

**Плюсы:** мало таблиц, простое RLS, ≥3 CRUD. **Минусы:** нет `user_settings`; debug только в Storage; чанки не нормализованы.

#### Вариант B — Operational (рекомендуемый под ТЗ + ДЗ)

**Таблицы (6):** A + `user_settings` + `generation_chunks`

```text
profiles 1──1 user_settings
generation_runs 1──N generation_chunks
generation_chunks 1──N test_cases (опциональный FK)
```

| Таблица | Дополнительно к A |
|---------|-------------------|
| `user_settings` | `user_id` PK, `chunk_size`, `chunk_overlap`, `chunk_method`, `has_api_token` (bool; токен — `.env`/Vault), `updated_at` |
| `generation_chunks` | `id`, `run_id`, `chunk_index`, `content_preview` или `storage_path`, `status`, `retry_count`, `raw_response_path`, `error_message` |

**Плюсы:** debug по ТЗ, настройки, retry по чанку, история. **Минусы:** чуть больше миграций/API.

#### Вариант C — Extended (roadmap / learning)

**Таблицы (9–10):** B + `exports` + `prompt_templates` + `feedback` (+ опц. `project_contexts`)

| Таблица | Назначение |
|---------|------------|
| `exports` | CSV/DOCX: `run_id`, `format`, `storage_path`, `row_count` |
| `prompt_templates` | версии DEFAULT/CHUNK system prompts |
| `feedback` | оценка run/case (`rating`, `comment`) |
| `project_contexts` | глоссарий/контекст проекта для промпта |

**Плюсы:** learning loop. **Минусы:** избыточно для MUST MVP и сроков ДЗ.

### 1.6. Сравнение и рекомендация

| Критерий | A | B | C |
|----------|---|---|---|
| Покрытие MUST ТЗ | да (debug через Storage) | да | да |
| История (NICE) | да | да | да |
| Debug как в ТЗ | частично | да | да |
| User settings UI | нет (env) | да | да |
| Сложность / срок ДЗ | низкая | средняя | высокая |

**Рекомендация архитектора:** **вариант B**. C — phase 2.

### 1.7. Выбранная схема — **B Operational** (реализовано)

**Миграция:** [`supabase/migrations/20260928143000_init_variant_b.sql`](supabase/migrations/20260928143000_init_variant_b.sql)

```text
auth.users ──1:1── profiles ──1:1── user_settings
                 │
                 ├──1:N── documents ──1:N── generation_runs
                 │                              │
                 │                              ├──1:N── generation_chunks
                 │                              │              │
                 │                              └──1:N── test_cases ──(N:1 опц.)─┘
```

| Таблица | Поля (кратко) | Связи |
|---------|---------------|--------|
| `profiles` | `id`→auth.users, `display_name`, timestamps | 1:1 user |
| `user_settings` | `user_id`, `chunk_size/overlap/method`, `has_api_token` | 1:1 profile |
| `documents` | filename, mime, `size_bytes`≤100MiB, `storage_path`, `status`, page/chars, error | N:1 user |
| `generation_runs` | document_id, status pipeline, chunk params snapshot, csv path, case_count, times | N:1 document |
| `generation_chunks` | run_id, chunk_index, preview/path, status, retry, raw_response_path | N:1 run; unique(run,index) |
| `test_cases` | name, status, step, expected_result, sort_order, optional chunk_id | N:1 run |

Библиотека промптов и шаблонов (вариант A, [#55](https://github.com/Sintik1/Qa_Asistant/issues/55)): `user_prompts` и `scenario_templates`, обе с `user_id` → `profiles` и RLS. Это именованный текст для одного прогона. `case_chunks` по-прежнему только для RAG и не заполняется при сохранении библиотеки.

**Корректировки относительно черновика:**
- `user_id` денормализован на `generation_chunks` и `test_cases` → простые RLS-политики.
- Token Leopold **не** в таблице (только `has_api_token`).
- CHECK на размер файла 100 МБ; enums статусов; trigger `on_auth_user_created` → profile + settings.
- Базовый RLS включён в миграции (уточнение Auth/CORS — шаг 5 ДЗ).

### 1.8. Безопасность (шаг 5) — **реализовано**

Issue: [#25](https://github.com/Sintik1/Qa_Asistant/issues/25). Выбран **вариант A: Supabase Auth**.

#### Что сделано

| Область | Реализация |
|---------|------------|
| Auth | Supabase Auth email/password; FE `/auth` + `AuthProvider` + `AuthLayout`; signup trigger → profile/settings |
| RLS (tables) | Owner isolation `user_id = auth.uid()` / `id = auth.uid()` (миграция Variant B) |
| RLS (Storage) | Policies по prefix `auth.uid()`; доп. `debug` update/delete, `exports` update |
| Flask JWT | `app/auth.py` — HS256 через `SUPABASE_JWT_SECRET` (fallback: Auth `/user`); `g.user_id` из `sub` |
| Bypass | `AUTH_DEV_BYPASS=1` только локально; **игнорируется** при production/PaaS/`PUBLIC_DEPLOY=1` |
| CORS | `CORS_ORIGINS` whitelist; credentials + `Authorization` |
| Secrets | `.env` / `.gitignore`; anon на FE; `SERVICE_ROLE` / JWT secret / AI token — только server |

#### Поток

```text
React /auth ──signUp/signIn──► Supabase Auth ──JWT──► session
React API ──Authorization: Bearer <jwt>──► Flask middleware ──g.user_id──► services → PostgREST (RLS)
```

#### Локальный запуск Auth

1. Скопировать `.env.example` → `.env` и `qa-assistant/.env.example` → `qa-assistant/.env.local`.
2. Dashboard → Settings → API: `anon`, `service_role`, **JWT Secret**.
3. Заполнить `VITE_SUPABASE_*`, `SUPABASE_JWT_SECRET`, `CORS_ORIGINS`, `VITE_API_BASE_URL`.
4. FE: `npm run dev` → `/auth` → после login — Home/Settings.
5. Flask: `flask --app wsgi run -p 5001` — защищённые `/api/*` требуют Bearer JWT.

---

## 2. Инструкции по развертыванию

### 2.0. Выбор инфраструктуры (ДЗ шаг 2) — **принято: вариант A Supabase**

Issue: [#21](https://github.com/Sintik1/Qa_Asistant/issues/21)

#### Требования проекта, влияющие на выбор

| Требование | Источник | Что нужно от инфраструктуры |
|------------|----------|------------------------------|
| Postgres + миграции Variant B | ДЗ шаг 1, ТЗ | Управляемая БД или Docker Postgres |
| Auth (регистрация/вход) | ДЗ шаг 5 | Готовый Auth или своя реализация |
| RLS / изоляция пользователей | ДЗ шаг 5, безопасность | Policies в Postgres или middleware |
| Storage файлов (upload ≤100 МБ, debug, CSV) | ТЗ MUST | Object storage + пути в БД |
| API ≥3 CRUD + доменный generate | ДЗ шаг 4, ТЗ | PostgREST и/или Flask |
| Секреты вне репо | ТЗ / `.cursorrules` | `.env`, не коммитить ключи |
| Срок сдачи ДЗ / учебный scope | ДЗ | Быстрый путь до e2e |
| Уже есть миграция под Supabase | `supabase/migrations/` | Совместимость с Auth schema |

#### Сравнение вариантов

| Критерий | A — Supabase (BaaS) | B — Self-hosted (Postgres Docker на VPS) |
|----------|---------------------|------------------------------------------|
| Postgres + миграции SQL | Да (SQL Editor / CLI) | Да (свой Postgres) |
| Auth из коробки | Supabase Auth | Писать самим (JWT/sessions) |
| RLS | Встроено + Dashboard | Нужен свой middleware + политики вручную |
| Storage | Buckets + policies | S3/MinIO или диск на VPS + свой API |
| REST CRUD | PostgREST автоматически | Только Flask (больше кода) |
| Logs | Supabase Logs | journald / свой стек |
| Стоимость старта | Free tier обычно хватает для ДЗ | VPS (~$/мес) + админ-время |
| Ops-нагрузка | Низкая | Высокая (OS, Docker, TLS, бэкапы, firewall) |
| Соответствие уже сделанной схеме | Триггер на `auth.users`, RLS | Нужен свой `users` + переписать trigger/RLS |
| Риск для сроков ДЗ | Низкий | Высокий (VPS + Auth + Storage + CORS) |

#### Решение

**Выбран вариант A: Supabase (BaaS).**

**Обоснование:**
1. ДЗ явно требует Auth, RLS, CRUD и (по сути) быстрый путь к работающему приложению — это ядро Supabase.
2. Миграция Variant B уже завязана на `auth.users` и RLS — self-hosted потребовал бы перепроектирования.
3. ТЗ требует хранение upload/debug артефактов вне git — Storage Supabase закрывает это без MinIO/VPS.
4. Flask остаётся для Leopold/generate (доменная логика) — гибрид «Supabase persistence + Flask AI» лучше стыкуется с Clean Architecture проекта, чем «голый Postgres + всё писать с нуля».
5. Self-hosted не даёт преимуществ для текущего MVP (один продукт, учебная сдача), но сильно увеличивает ops.

**Вариант B (self-hosted) — не выбран.** Подготовка VPS **не выполняется**. Краткий fallback описан в §2.5 на случай смены требований.

#### Целевая топология (после выбора)

```text
React (Vite) ──JWT──► Supabase Auth / PostgREST / Storage
       │
       └──HTTP──► Flask (upload/generate/Leopold) ──service role──► Supabase
```

### 2.1. Предварительные требования

- Node.js (frontend `qa-assistant/`)
- Python 3.14+ (Flask backend)
- Аккаунт [Supabase](https://supabase.com) — **обязателен** (выбранный путь)
- Cursor MCP `user-supabase` (см. §2.2)
- Supabase CLI (опционально; для ДЗ достаточно MCP)
- VPS **не требуется**

### 2.2. Supabase — проект и MCP (шаг 3)

| Параметр | Значение |
|----------|----------|
| project_ref | `revyywfeeqdmlgrbakpj` |
| API URL | `https://revyywfeeqdmlgrbakpj.supabase.co` |
| MCP server | в `~/.cursor/mcp.json` → namespace `user-supabase` |
| Auth MCP | выполнено (`mcp_auth`) |

**Сделано через MCP:**
1. `apply_migration` → `init_variant_b` (6 таблиц + RLS + signup trigger)
2. `apply_migration` → `harden_auth_triggers` (search_path + revoke EXECUTE)
3. Storage buckets: `documents`, `debug`, `exports` (private) + policies по prefix `auth.uid()`
4. Проверено: `list_tables` — все 6 с `rls_enabled=true`
5. Шаг 5: `apply_migration` → `security_storage_policies` (debug update/delete, exports update)

**Локальные артефакты:**
- `supabase/migrations/20260928143000_init_variant_b.sql`
- `supabase/migrations/20260928140000_harden_auth_triggers.sql`
- `supabase/migrations/20261003183000_security_storage_policies.sql`
- `.env.example` (ключи — плейсхолдеры; реальные — из Dashboard / MCP `get_publishable_keys`)

### 2.3. Переменные окружения

Скопировать `.env.example` → `.env` и `qa-assistant/.env.local` (из `qa-assistant/.env.example`).

| Переменная | Где | Назначение |
|------------|-----|------------|
| `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` | FE | Auth + PostgREST (publishable) |
| `SUPABASE_URL` / `SUPABASE_ANON_KEY` | Flask | fallback verify через Auth `/user` |
| `SUPABASE_JWT_SECRET` | Flask | локальная проверка JWT (предпочтительно) |
| `SUPABASE_SERVICE_ROLE_KEY` | Flask only | обход RLS на сервере; **никогда** во FE |
| `CORS_ORIGINS` | Flask | whitelist фронтенда |
| `QA_ASISTANT_API_TOKEN` | Flask | Ollama, либо Leopold, если нет `LEOPOLD_TOKEN` |
| `LEOPOLD_TOKEN` / `LEOPOLD_API_URL` | Flask | Нативный Leopold (`AI_PROVIDER=leopold`); те же поля, что в TestSites |

`SUPABASE_SERVICE_ROLE_KEY` и `SUPABASE_JWT_SECRET` — **только** сервер, никогда во frontend / git.

### 2.4. Локальный запуск (полный стек)

**Требования:** Node.js 20+, Python 3.9+ (целевой 3.14+), Docker (опц. только для UI), Ollama (учёба) или Leopold token, ключи Supabase.

```bash
# 1) Env
cp .env.example .env
cp qa-assistant/.env.example qa-assistant/.env.local
# заполнить SUPABASE_* / VITE_SUPABASE_* / SUPABASE_JWT_SECRET / SERVICE_ROLE

# 2) AI (учёба на M1 8GB)
./scripts/setup_ollama.sh 1.5b
# в отдельном терминале: ollama serve

# 3) Backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# macOS: порт 5000 часто занят AirTunes — используйте 5001
flask --app wsgi run -p 5001

# 4) Frontend (другой терминал)
cd qa-assistant && npm install && npm run dev
# http://127.0.0.1:5173  →  /auth → регистрация/вход → генерация

# Либо интерфейс и API одной командой. Node не нужен:
python run.py
# http://127.0.0.1:5001/login
```

Страницы `templates/` (вход, генерация, чат, анализ логов, настройки) отдаёт Flask. Каталог `qa-assistant/` — прежний React-интерфейс, для `python run.py` он не требуется ([#59](https://github.com/Sintik1/Qa_Asistant/issues/59)).

**Проверка:** `curl -s http://127.0.0.1:5001/api/health | jq` → `persist` ≈ `supabase`, блок `.ai` заполнен.  
**UI-only Docker:** `docker compose up --build` → http://localhost:8080 (нужен отдельно запущенный Flask + env).

Подробнее по smoke/QA: [`docs/FULL_QA_REPORT.md`](docs/FULL_QA_REPORT.md), [`README.md`](README.md).

### 2.5. Self-hosted (отклонённый альтернативный путь)

Если когда-либо понадобится полный контроль / air-gap:
1. VPS + Docker Compose: `postgres`, опционально `minio`, Flask, nginx.
2. Переписать signup без `auth.users` (своя таблица `users`).
3. Реализовать Auth + middleware вместо RLS (или RLS вручную).
4. Бэкапы `pg_dump`, TLS, firewall.

**Для текущего ДЗ не используется.**

---

## 3. Описание API endpoints

Реализован **вариант C (гибрид)** — Issue [#23](https://github.com/Sintik1/Qa_Asistant/issues/23). Ниже — контракт и варианты, рассмотренные на gate шага 4.

### 3.0. Минимальный контракт CRUD (≥3 операции)

Достаточно для ДЗ (≥3 операции) и истории из ТЗ (NICE):

| Операция | Ресурс | Смысл |
|----------|--------|--------|
| **C**reate | `documents` или `generation_runs` | создать документ / прогон |
| **R**ead | `generation_runs` (+ `test_cases`) | список / детали |
| **U**pdate | `test_cases` или `user_settings` | правка кейса / настроек |
| **D**elete | `generation_runs` или `documents` | удалить прогон / документ |

Домен ТЗ (upload → generate → CSV) — поверх CRUD; Leopold **не** через PostgREST.

### 3.1. Варианты реализации (на выбор)

#### Вариант A — только Supabase REST (PostgREST + Client)

Frontend → `@supabase/supabase-js` / REST напрямую к таблицам. Auth JWT → RLS.

| Плюсы | Минусы |
|-------|--------|
| Быстро закрыть «≥3 CRUD» | Нет единого Flask error contract для generate |
| Меньше кода backend | Upload/AI всё равно нужен отдельный сервер позже |
| RLS из коробки | Сложнее валидировать бизнес-правила ТЗ на сервере |

**Endpoints (PostgREST):**  
`POST/GET/PATCH/DELETE /rest/v1/documents|generation_runs|test_cases|user_settings`

#### Вариант B — только Flask CRUD (+ Supabase как БД)

Frontend → только Flask. Flask с JWT пользователя (или service role + проверка) пишет в Supabase/Postgres через Repository.

| Плюсы | Минусы |
|-------|--------|
| Единый API и ошибки ТЗ | Больше кода на шаге 4 |
| Clean Architecture / Pytest как в `.cursorrules` | Нужен каркас Flask с нуля |
| Готовность к generate на том же сервере | Дублирует часть PostgREST |

**Минимум путей Flask:**  
`POST/GET /api/documents`, `GET/POST /api/runs`, `GET/PATCH/DELETE /api/test-cases/<id>`, `GET/PATCH /api/settings`

#### Вариант C — гибрид (рекомендация)

- **CRUD истории / settings / test_cases** — Supabase Client (PostgREST + RLS)  
- **Домен** upload / generate / export / Leopold — Flask  
- Единый error JSON на Flask; на Supabase — HTTP-коды + маппинг на FE

| Плюсы | Минусы |
|-------|--------|
| Совпадает с уже выбранной infra (шаг 2) | Два клиента на FE (Supabase + Flask) |
| Быстрый CRUD для ДЗ + путь к AI | Нужна дисциплина: секреты только Flask |
| Соответствует skills api/backend/data | Чуть сложнее docs |

### 3.2. Рекомендуемый набор endpoints (если C)

**Supabase REST (автоматический):**

| Метод | Таблица | CRUD |
|-------|--------|------|
| `GET` | `generation_runs` | R |
| `POST` | `generation_runs` | C |
| `PATCH` | `test_cases` | U |
| `DELETE` | `generation_runs` | D |

**Flask (свой API, каркас на шаге 4 или 4+generate):**

| Метод | Path | Назначение |
|-------|------|------------|
| `GET` | `/api/health` | health |
| `POST` | `/api/documents` | upload + meta в Supabase Storage/DB |
| `POST` | `/api/runs/<id>/generate` | пайплайн AI (можно stub на шаге 4) |
| `GET` | `/api/runs/<id>/export.csv` | CSV |

### 3.3. Обработка ошибок (обязательно во всех вариантах)

Единый JSON (как `qa-assistant-api`):

```json
{ "error": { "code": "INVALID_FORMAT", "message": "…текст из ТЗ…" } }
```

| Класс | HTTP | Примеры `code` | Сообщение |
|-------|------|----------------|-----------|
| Валидация | 400 / 422 | `INVALID_FORMAT`, `FILE_TOO_LARGE`, `EMPTY_FILE`, `CORRUPT_FILE` | `ERROR_MESSAGES` FE |
| Бизнес / данные | 404 / 422 | `NO_REQUIREMENTS`, `NOT_FOUND`, `INVALID_CSV` | ТЗ |
| Auth | 401 / 403 | `UNAUTHORIZED`, `FORBIDDEN`, `MISSING_TOKEN`, `INVALID_TOKEN` | ТЗ / JWT |
| Внешний AI | 502 / 503 / 429 | `API_UNAVAILABLE`, `API_503`, `API_429`, `API_EMPTY` | ТЗ |
| Сервер | 500 | `INTERNAL_ERROR` | без stack/token leak |

Дополнительно: CORS errors → понятный FE fallback; network / 401 / 403 UX — шаг 7 (ниже).

### 3.3.1. Шаг 7 — ошибки и логирование (вариант B, реализовано)

Issue: [#27](https://github.com/Sintik1/Qa_Asistant/issues/27)

**Обработка ошибок (Flask):**
- Единый JSON + опциональные `cause` и `request_id`:  
  `{ "error": { "code", "message", "cause", "request_id" } }`
- `cause` есть, когда сбой пришёл от Ollama, Leopold или другого исключения. Токены и пароли в тексте заменяются на `[скрыто]`. Страницы Flask рисуют тот же текст в блоке «Причина» ([#63](https://github.com/Sintik1/Qa_Asistant/issues/63)).
- HTTP: **401** `UNAUTHORIZED`, **403** `FORBIDDEN`, **422** validation, **404**, **500** `INTERNAL_ERROR` (без stack/token leak клиенту)
- FE: `resolveApiError` → сообщения ТЗ; 401/403 → `/auth`; `INVALID_TOKEN`/`MISSING_TOKEN` → `/settings`; сеть (`TypeError`) → `API_UNAVAILABLE`
- Корреляция: FE шлёт `X-Request-Id`, Flask эхо в ответе и в логах

**Логи на сервере (self-hosted Flask):**
- Модуль `infrastructure/logging_setup.py` — JSON lines (stdout + `logs/app.log`, rotating)
- Поля: `ts`, `level`, `request_id`, `user_id`, `method`, `path`, `status`, `error_code`, `duration_ms`
- Env: `LOG_LEVEL`, `LOG_JSON`, `LOG_TO_FILE`, `LOG_DIR`, `LOG_FILE` (см. `.env.example`)

**Supabase Logs:**
- Dashboard → Project → **Logs** (API / Postgres / Auth / Storage)
- Cursor MCP `user-supabase` → `query_logs` (ClickHouse SQL по таблице `logs`, окно ≤24h)
- Пример: вставить фрагмент из Dashboard в `python tools/analyze_logs.py --stdin`

**AI-анализ логов:**
- CLI: `python tools/analyze_logs.py` / `--file` / `--stdin`
- API: `POST /api/admin/analyze-logs` (JWT; опц. `X-Admin-Token` = `LOG_ANALYZE_ADMIN_TOKEN`; флаг `LOG_ANALYZE_ENABLED`)
- Use case: `core/log_analyzer.py` → текущий AI provider (Ollama/Leopold)

### 3.4. Выбранный вариант API — **C (реализовано)**

Issue: [#23](https://github.com/Sintik1/Qa_Asistant/issues/23)

**AI (два режима):**
| Режим | Когда | Модель | Env |
|-------|-------|--------|-----|
| **ollama** (default для учёбы) | локальная отладка | **M1 8GB → `qwen2.5:1.5b`**; опц. `3b` | `AI_PROVIDER=ollama`, `AI_OLLAMA_SIZE=1.5b` |
| **leopold** | ТЗ / «прод» | `Qwen/Qwen3-Next-80B-A3B-Instruct-FP8` | `AI_PROVIDER=leopold` + `LEOPOLD_API_URL` (`…/api/1.0/lleopold/chatMulti`) + token |

Код: `integrations/ai_client.py` (OpenAI-compatible), `integrations/leopold_client.py` (обёртка).  
Скрипт: `scripts/setup_ollama.sh [7b|14b]`.  
Smoke: `POST /api/ai/ping`, статус в `GET /api/health` → `.ai`.

**Flask endpoints (свой API):**

| Метод | Path | CRUD / роль | Статус |
|-------|------|-------------|--------|
| `GET` | `/api/health` | health + ai config (provider/model) | done |
| `POST` | `/api/ai/ping` | smoke-вызов Ollama/Leopold | done |
| `GET`/`PUT` | `/api/ai/provider` | текущий провайдер и переключение `ollama` ↔ `leopold` | done ([#50](https://github.com/Sintik1/Qa_Asistant/issues/50)) |
| `POST` | `/api/documents` | **C**reate document meta | done |
| `POST` | `/api/documents/upload` | multipart upload + extract + Storage | done (шаг 7b) |
| `GET` | `/api/documents` | **R**ead list | done |
| `GET` | `/api/documents/<id>` | **R**ead one | done |
| `POST` | `/api/runs` | **C**reate run | done |
| `GET` | `/api/runs` | **R**ead list | done |
| `GET` | `/api/runs/<id>` | **R**ead one | done |
| `DELETE` | `/api/runs/<id>` | **D**elete | done |
| `GET` | `/api/runs/<id>/test-cases` | **R**ead cases | done |
| `PATCH` | `/api/test-cases/<id>` | **U**pdate case | done |
| `GET`/`PATCH` | `/api/settings` | settings | done |
| `POST` | `/api/runs/<id>/generate` | AI generate → cases (+ RAG enrich). Необязательный `template_text` дописывается к примерам этого прогона | done (шаг 6 / [#36](https://github.com/Sintik1/Qa_Asistant/issues/36); шаблон — [#55](https://github.com/Sintik1/Qa_Asistant/issues/55)) |
| `GET`/`POST`/`PATCH`/`DELETE` | `/api/prompts` | библиотека промптов пользователя | done ([#55](https://github.com/Sintik1/Qa_Asistant/issues/55)) |
| `GET`/`POST`/`PATCH`/`DELETE` | `/api/scenario-templates` | библиотека шаблонов сценариев | done ([#55](https://github.com/Sintik1/Qa_Asistant/issues/55)) |
| `POST` | `/api/library/extract-text` | текст файла требований или шаблона на один прогон, без записи документа и без лимита 20 000 | done ([#55](https://github.com/Sintik1/Qa_Asistant/issues/55), [#56](https://github.com/Sintik1/Qa_Asistant/issues/56)) |
| `POST` | `/api/chat` | RAG Q&A: embed → pgvector match (`document_chunks` + опц. `case_chunks`) → grounded answer | done ([#36](https://github.com/Sintik1/Qa_Asistant/issues/36), [#43](https://github.com/Sintik1/Qa_Asistant/issues/43)) |
| `POST` | `/api/rag/templates` | загрузка шаблонов кейсов в `case_chunks` | done ([#36](https://github.com/Sintik1/Qa_Asistant/issues/36)) |
| `POST` | `/api/rag/index-cases` | явный index проверенных кейсов (не auto после generate) | done ([#36](https://github.com/Sintik1/Qa_Asistant/issues/36)) |
| `POST` | `/api/admin/analyze-logs` | AI анализ логов (шаг 7) | done |

**Supabase REST (автоматический, параллельно для FE):**  
`GET/POST/PATCH/DELETE https://revyywfeeqdmlgrbakpj.supabase.co/rest/v1/{documents|generation_runs|test_cases|user_settings}` + JWT + RLS.

**Запуск:**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
flask --app wsgi run -p 5000
# tests:
pytest tests/test_api_smoke.py tests/test_api_error_contract.py -q
```

Persistence Flask-слоя: **Supabase PostgREST** при `PERSIST_BACKEND=auto|supabase` + `SUPABASE_URL`/`SUPABASE_ANON_KEY` (JWT пользователя → RLS). Pytest / `PERSIST_BACKEND=memory` — in-memory. Опционально `SUPABASE_SERVICE_ROLE_KEY` (Storage + admin confirm). Health: `persist` field.

### 3.5. Формат ошибок (реализовано + шаг 7)

```json
{
  "error": {
    "code": "UNAUTHORIZED",
    "message": "Требуется авторизация.",
    "request_id": "fe-…-uuid"
  }
}
```

Коды: `UNAUTHORIZED`, `FORBIDDEN`, `NOT_FOUND`, `VALIDATION_ERROR`, `INVALID_FORMAT`, `FILE_TOO_LARGE`, `MISSING_TOKEN`, `INVALID_TOKEN`, `API_*`, `INTERNAL_ERROR`.

Pytest: `tests/test_logging_and_errors.py` + `tests/test_api_error_contract.py`.

---

## 4. Примеры запросов

### 4.0. Ollama + Qwen (учёба) — MacBook Air M1 8GB

**Выбор модели:** `qwen2.5:1.5b` (~1 GB). Не ставить 7B/14B на 8GB.  
**macOS 13 Ventura:** свежий Ollama.app (0.35+) требует macOS 14 — скрипт ставит **Ollama v0.6.5** в `~/.local/ollama-v0.6.5`.

```bash
./scripts/setup_ollama.sh 1.5b
# держать сервер: ollama serve   (PATH: ~/.local/bin)
cp .env.example .env   # модель уже 1.5b

source .venv/bin/activate
flask --app wsgi run -p 5000

curl -s http://localhost:5000/api/health | jq .ai
curl -s -X POST http://localhost:5000/api/ai/ping \
  -H 'Content-Type: application/json' -d '{"prompt":"ping"}' | jq
```

### 4.1. Health

```bash
curl -s http://localhost:5000/api/health | jq
```

### 4.2. CRUD (Flask)

```bash
# Create document
curl -s -X POST http://localhost:5000/api/documents \
  -H 'Content-Type: application/json' -H 'X-User-Id: 11111111-1111-4111-8111-111111111111' \
  -d '{"original_filename":"reqs.md","size_bytes":120}' | jq

# Create run (подставьте DOCUMENT_ID)
curl -s -X POST http://localhost:5000/api/runs \
  -H 'Content-Type: application/json' -H 'X-User-Id: 11111111-1111-4111-8111-111111111111' \
  -d '{"document_id":"DOCUMENT_ID","chunk_method":"header"}' | jq

# List runs
curl -s http://localhost:5000/api/runs -H 'X-User-Id: 11111111-1111-4111-8111-111111111111' | jq

# Update test case
curl -s -X PATCH http://localhost:5000/api/test-cases/CASE_ID \
  -H 'Content-Type: application/json' -H 'X-User-Id: 11111111-1111-4111-8111-111111111111' \
  -d '{"step":"1. Open app"}' | jq

# Delete run
curl -s -o /dev/null -w '%{http_code}\n' -X DELETE \
  http://localhost:5000/api/runs/RUN_ID \
  -H 'X-User-Id: 11111111-1111-4111-8111-111111111111'

# Generate (нужен AI: Ollama/Leopold; в тестах — FakeAi)
curl -s -X POST http://localhost:5000/api/runs/RUN_ID/generate \
  -H 'Content-Type: application/json' -H 'X-User-Id: 11111111-1111-4111-8111-111111111111' \
  -d '{"requirements_text":"User can log in.","task_name":"Auth"}' | jq
```

### 4.3. Auth (Supabase)

SignUp / SignIn — шаг 5 ДЗ. Flask CRUD: `Authorization: Bearer <jwt>` (prod); `X-User-Id` только testing / `AUTH_DEV_BYPASS`.

### 4.4. Frontend ↔ API (шаг 6) — **реализовано (вариант B)**

Issue: [#26](https://github.com/Sintik1/Qa_Asistant/issues/26)

**Выбрано:** вариант **B** (полный happy-path). Axios не добавлялся.

#### Backend

| Метод | Path | Назначение |
|-------|------|------------|
| `POST` | `/api/runs/<id>/generate` | AI → parse CSV cases → persist; body: `requirements_text`, `task_name`, `prompt` |

Код: `core/services.py` (`GenerationService`), `core/case_parser.py`, thin route в `app/routes.py`.  
Pytest: `tests/test_api_generate.py`, `tests/test_case_parser.py` (+ smoke/error/auth) — **24 passed**.

#### Frontend

| Артефакт | Роль |
|----------|------|
| `qa-assistant/src/api/*` | typed client: documents, runs, settings, errors |
| `hooks/useTestCaseGeneration.ts` | document → run → generate → UI cases (без mock) |
| `hooks/useSettingsApi.ts` | GET/PATCH settings |
| `HomePage` / `SettingsPage` | реальные данные; mock hint убран |
| Клиент | `@supabase/supabase-js` + `apiFetch` (Bearer JWT) |

**Поток:** validate file → read text (.md) / metadata stub (pdf/docx) → `POST /api/documents` → `POST /api/runs` → `POST …/generate` → CSV download как раньше.

**Ограничения шага 6 (сняты в 7b):** multipart + extract — см. §4.6. Leopold token остаётся в server `.env`, UI ставит `has_api_token`.

### 4.7. RAG chat ([#43](https://github.com/Sintik1/Qa_Asistant/issues/43))

```bash
curl -s -X POST "$API/api/chat" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"question":"Какой срок рассрочки?","include_cases":true}' | jq
```

Поток: JWT → embed(question) → RPC `match_document_chunks` (+ `match_case_chunks`) → LLM только по хитам → `{ answer, citations[] }`. UI: вкладка «Чат по проекту» (`/chat`).

### 4.5. Ошибки, логи, AI-анализ (шаг 7)

```bash
# 401 без auth — смотри request_id в JSON и заголовке
curl -si http://localhost:5000/api/runs -H 'X-Skip-Auth: 1' -H 'X-Request-Id: demo-401'

# 403 доступ (test endpoint только при TESTING=1 / pytest)
# В проде: FORBIDDEN при LOG_ANALYZE_ENABLED=0 или неверном X-Admin-Token

# AI-анализ inline-лога (нужен AUTH_DEV_BYPASS=1 или JWT + AI)
curl -s -X POST http://localhost:5000/api/admin/analyze-logs \
  -H 'Content-Type: application/json' \
  -H 'X-User-Id: 11111111-1111-4111-8111-111111111111' \
  -d '{"text":"{\"level\":\"WARNING\",\"error_code\":\"UNAUTHORIZED\",\"status\":401}"}' | jq

# CLI (файл или вставка Supabase Logs)
python tools/analyze_logs.py --max-lines 150
# Dashboard → Logs → copy →:
# pbpaste | python tools/analyze_logs.py --stdin
```

**Supabase Logs (MCP):** `query_logs` с SQL вида  
`select id, timestamp, event_message from logs where source = 'postgres_logs' order by timestamp desc limit 20`.

### 4.6. Upload + extract (шаг 7b, вариант B)

Issue: [#28](https://github.com/Sintik1/Qa_Asistant/issues/28)

| Компонент | Роль |
|-----------|------|
| `core/doc_reader.py` | PDF (`pypdf`), DOCX (`python-docx`), MD; legacy OLE `.doc` → `CORRUPT_FILE` (нужен конвертер later) |
| `infrastructure/document_storage.py` | Supabase Storage bucket `documents` (service role) + local fallback `uploads/documents/` |
| `POST /api/documents/upload` | multipart `file` → extract → persist → `{ document, text, char_count }` |
| FE `uploadDocument` | заменяет client stub в `useTestCaseGeneration` |

```bash
curl -s -X POST http://localhost:5000/api/documents/upload \
  -H 'X-User-Id: 11111111-1111-4111-8111-111111111111' \
  -F 'file=@./reqs.md;type=text/markdown' | jq '.document.status,.char_count'
```

Ошибки extract: `INVALID_FORMAT`, `FILE_TOO_LARGE`, `EMPTY_FILE`, `NO_REQUIREMENTS`, `CORRUPT_FILE`.  
Generate без `requirements_text` читает sidecar `extracted.txt` из storage.

Pytest: `tests/test_doc_reader.py`, `tests/test_api_upload_extract.py`.

---

## 5. Процесс разработки с AI

### 5.1. Роль AI-агента

Senior Python Developer: проектирование схемы, миграции, Flask API, интеграция с Supabase; ревью SQL и RLS; генерация тестов и документации.

### 5.2. Workflow на каждый шаг ДЗ

1. Пользователь — промпт с номером шага (1–9) и scope.
2. Агент — Issue в GitHub (если новый шаг) + выполнение + обновление **этого файла** (разделы 1–4 по необходимости, раздел 6 — всегда).
3. Агент — **полное** обновление `development_report.md` по `.cursorrules` §11 (не только журнал: процесс, техники AI, промпты, проблемы, выводы + строка журнала со ссылкой сюда).
4. Код и инфраструктура — по **всем** правилам проекта: Repository/UoW, Pytest, API-контракт, без секретов в репо, scope ТЗ/Figma; skills `qa-assistant-*` по области задачи.
5. Коммит — только по запросу пользователя.

### 5.2.1. Что не отменяется на backend ДЗ

| Область | Источник |
|---------|----------|
| Issues + `development_report.md` | `.cursorrules` §10–11 |
| Архитектура, SQL, секреты, тесты | `.cursorrules` §5–9, §17, §19–20 |
| Backend/API/data | skills backend, data, api, testing |
| Frontend (шаги 6–8) | skills ui, react; UI rules |
| Трекинг backend артефакта | `.cursorrules` §12, `backend-homework-dz.mdc` |

### 5.4. Шаг 6 — промпт и результат

**Запрос:** Senior FullStack; клиент, хуки, load/send, убрать mock; сначала решение → после OK код → коммит. Затем выбор **`b`**.

**Результат:** Issue [#26](https://github.com/Sintik1/Qa_Asistant/issues/26).
- FE: `src/api/*`, `useTestCaseGeneration` / `useSettingsApi` на Flask
- BE: `POST /api/runs/<id>/generate` + `case_parser`
- Pytest API+parser+auth: **24 passed**
- Vitest: npm недоступен в среде агента — прогон локально у пользователя
- Коммит — после явной просьбы

### 5.3. Применённые техники (накопительно)

| Техника | Когда |
|---------|--------|
| Архитектурное обсуждение без кода | План Supabase, ER, scope ДЗ |
| Role/Task/Context/Format + варианты схем | Шаг 1 ДЗ: 3 варианта до миграций (gate) |
| Mapping ТЗ → сущности | MUST/SHOULD/NICE → таблицы |
| Decision matrix infra A vs B | Шаг 2 ДЗ: требования → выбор Supabase |
| MCP auth + remote apply_migration | Шаг 3: `user-supabase` → project `revyywfeeqdmlgrbakpj` |

### 5.4. Примеры промптов и результатов

#### Промпт: согласование режима ДЗ + `backend_documentation.md`

**Запрос:** по каждому шагу ДЗ отдельные промпты; фиксация в `backend_documentation.md` (архитектура, деплой, API, примеры, AI-процесс); при необходимости — правки cursorrules.

**Результат:** создан каркас `backend_documentation.md`; добавлены `.cursorrules` §12 и правило `.cursor/rules/backend-homework-dz.mdc`; предварительная архитектура Supabase + Flask + React.

#### Промпт: Шаг 1 ДЗ — проектирование БД (варианты)

**Запрос:** Role архитектор БД; Task — сущности/связи/поля, SQL, миграции; Context — ТЗ + project_description; Format — сначала 2–3 варианта на выбор.

**Результат:** Issue [#20](https://github.com/Sintik1/Qa_Asistant/issues/20). Варианты A/B/C; gate до выбора.

#### Промпт: выбор B + миграции

**Запрос:** `b`

**Результат:** зафиксирован Variant B; миграция `supabase/migrations/20260928143000_init_variant_b.sql` (6 таблиц, enums, RLS, trigger signup); документация §1.7 обновлена.

#### Промпт: Шаг 2 ДЗ — выбор инфраструктуры

**Запрос:** выбрать A Supabase vs B self-hosted Postgres на VPS; обосновать; VPS готовить только если B.

**Результат:** Issue [#21](https://github.com/Sintik1/Qa_Asistant/issues/21). Выбран **A Supabase**. VPS не готовится. Обоснование и сравнение — §2.0.

#### Промпт: MCP + развёртывание на существующем проекте

**Запрос:** настроить MCP с `project_ref=revyywfeeqdmlgrbakpj` и подключиться для дальнейшей работы.

**Результат:** Issue [#22](https://github.com/Sintik1/Qa_Asistant/issues/22).
- `~/.cursor/mcp.json` + auth `user-supabase`
- URL: `https://revyywfeeqdmlgrbakpj.supabase.co`
- Миграции на cloud: `init_variant_b`, `harden_auth_triggers`
- Buckets + storage policies; `.env.example`

#### Промпт: Шаг 4 ДЗ — API (варианты → C → реализация)

**Запрос:** варианты API; затем `с` + вопрос про Qwen; «продолжай».

**Результат:** Issue [#23](https://github.com/Sintik1/Qa_Asistant/issues/23).
- Выбран **C**; Qwen — да (ТЗ / Leopold)
- Flask: `app/`, `core/`, `infrastructure/`, `integrations/leopold_client.py`
- Pytest: **8 passed** (`test_api_smoke`, `test_api_error_contract`)
- Docs §3.4–§4

### 5.5. Проблемы и решения

| Проблема | Решение |
|----------|---------|
| Риск over-engineering схемы под learning JSON | Разделить A/B/C; выбран B |
| Токен Leopold в БД vs ТЗ «только .env» | Только `has_api_token`; plaintext не в Postgres |
| RLS на child-таблицах через join | Денормализация `user_id` на chunks/test_cases |
| Self-hosted ломает миграцию на `auth.users` | Отклонён B; остаёмся на Supabase Auth |
| MCP `supabase` not found сразу после правки json | Namespace появился как `user-supabase` (needsAuth → mcp_auth) |
| Advisors: mutable search_path / SECURITY DEFINER executable | Миграция `harden_auth_triggers` + revoke EXECUTE |
| MCP issue form блокировала агента | Issue #23 через локальный `gh` |
| `app.py` vs пакет `app/` | Entrypoint `wsgi.py` |
| Selenium conftest ломал API pytest | Lazy `importorskip("selenium")` |

### 5.6. Выводы и рекомендации

- API C готов; для учёбы default **Ollama + qwen2.5:7b** (`AI_PROVIDER=ollama`).
- Leopold 72B — переключение env без смены кода.
- Шаг 5: JWT обязателен вне testing; FE Auth опционален только если нет `VITE_SUPABASE_*` (Vitest/mock).

### 5.9. Шаг 8 — Full QA (executed)

**Промпт:** Senior Fullstack QA; все API; ошибки; AI-отладка; Chrome DevTools happy path; при green — автотесты. Методика → **ок**.

**Результат ([#29](https://github.com/Sintik1/Qa_Asistant/issues/29)):**
- Live API: `scripts/live_api_full_qa.py` → **23/23** PASS — `docs/API_LIVE_TEST_REPORT.md`
- UI happy path (Chrome DevTools): upload → generate → CSV; reject `.exe` — `docs/UI_HAPPY_PATH_REPORT.md`
- Autotests: `tests/test_business_logic_full.py` + API suite → **59 passed**
- Local run: Flask **`:5001`** (`AUTH_DEV_BYPASS=1`), Vite `:5173`, Ollama `qwen2.5:1.5b`

**Фиксы в цикле QA:**
| Проблема | Решение |
|----------|---------|
| AirTunes на `:5000` | Flask + `VITE_API_BASE_URL` → **5001** |
| CORS `localhost` vs `127.0.0.1` | `CORS_ORIGINS` включает оба |
| Bypass без `X-User-Id` ломал FE | default user при `AUTH_DEV_BYPASS=1` |

### 5.8. Шаг 7 — ошибки и логирование

**Промпт:** Senior Backend (errors/logging); 3 варианта → выбор **B** → реализация → commit/push.

**Результат ([#27](https://github.com/Sintik1/Qa_Asistant/issues/27)):**
- Flask JSON logs + `request_id`; error JSON с `request_id`
- FE `resolveApiError` + redirect 401/403
- CLI `tools/analyze_logs.py` + `POST /api/admin/analyze-logs`
- Docs: Supabase Logs (Dashboard + MCP `query_logs`)
- Pytest: `tests/test_logging_and_errors.py` (+ suite) **32 passed** на выборке smoke/error/auth/generate/logging; Vitest errors **4 passed**

**Проблемы / решения:**
| Проблема | Решение |
|----------|---------|
| `caplog` не видит logger с `propagate=False` | Memory Handler в тесте |
| MCP `issue_write` form без Submit | Issue #27 через GitHub REST + `GITHUB_TOKEN` |

### 5.7. Шаг 5 — безопасность (Auth / RLS / CORS / secrets)

**Промпт:** Senior Backend + security; сначала аудит Supabase → proposal → OK → реализация.

**Результат ([#25](https://github.com/Sintik1/Qa_Asistant/issues/25)):**
- `app/auth.py` + middleware в `app/__init__.py`
- FE: `@supabase/supabase-js`, `/auth`, `RequireAuth`, `apiFetch` с Bearer
- Migration `security_storage_policies` на cloud
- Pytest: `tests/test_auth_jwt.py` + прежние API → **26 passed** (выборка auth/smoke/error/ai)
- Vitest **71**, `npm run build` OK

**Проблемы / решения:**
| Проблема | Решение |
|----------|---------|
| MCP Issue form без Submit | Issue через GitHub REST + `GITHUB_TOKEN` |
| Opaque Bearer без verify | PyJWT HS256 + audience `authenticated` |
| Storage gaps (debug/exports) | доп. policies update/delete |
| Ломать Vitest без env Supabase | `RequireAuth` пропускает, если клиент не сконфигурирован |

### 5.11. RAG + section parser ([#36](https://github.com/Sintik1/Qa_Asistant/issues/36))

**Промпт:** внедрить RAG (style / multi-doc / chat) на Supabase; парсить ТЗ по Heading и нумерации.

**Результат:**
- Leaf-section parser (`core/section_parser.py`); DOCX tables stay in-section
- `document_chunks` / `case_chunks` + match RPC; index on upload
- Generate: full leaf coverage + few-shot templates + related docs
- `POST /api/chat`, `POST /api/rag/templates`, `POST /api/rag/index-cases` (явный index после ревью), FE `/chat`
- Env: `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` / `EMBEDDING_DIMS=768`
- Пользовательская инструкция: [`docs/RAG_USAGE.md`](docs/RAG_USAGE.md)

**Верификация / автотесты (2026-10-03):**
- Pytest RAG: `tests/test_rag.py` + `test_rag_unit.py` + `test_rag_user_scenarios.py` + `test_section_parser.py` → **31 passed**
- Vitest: `src/api/chat.test.ts` + `src/pages/ChatPage.test.tsx` → **3 passed**
- Live smoke `scripts/live_rag_smoke.py`:
  - memory + `AUTH_DEV_BYPASS` → **PASS** (upload→templates→chat citations→generate→index-cases)
  - Supabase + JWT `demo.reviewer@qatest.local` + Ollama 1.5b → **PASS** (те же шаги; `document_chunks`/`case_chunks` в Table Editor)
- Замечание: без `SUPABASE_SERVICE_ROLE_KEY` bypass-upload в Supabase даёт RLS 401; для live нужен JWT пользователя

### 5.12. RAG project chat UI ([#43](https://github.com/Sintik1/Qa_Asistant/issues/43))

**Промпт:** отдельная страница чата; вопрос → поиск проектной информации в БД → наиболее подходящий ответ.

**Результат:**
- `RagService.chat`: retrieve по `document_chunks` и (по умолчанию) `case_chunks`; цитаты с `source_kind`
- `POST /api/chat` принимает `include_cases`
- FE `/chat`: тред, выбор документа, статус RAG, источники
- Pytest: chat из кейсов / skip cases; Vitest: ChatPage + chat client

### 5.10. Шаг 9 — оформление сдачи

**Промпт:** оформить результаты в `backend_documentation.md` (архитектура, деплой, API, примеры) и обновить README.

**Результат ([#33](https://github.com/Sintik1/Qa_Asistant/issues/33)):**
- Сводный блок «Итог сдачи» в начале документа
- Актуализированы §1.8, §2.4 (полный локальный стек), §3 (снят устаревший gate)
- README: FE+BE+Supabase, быстрый старт, ссылки на docs/QA
- Журнал §6: шаг 9 → Issue #33

---

### 5.13. Парсинг DOCX как в TestSites + нативный Leopold ([#47](https://github.com/Sintik1/Qa_Asistant/issues/47))

**Промпт:** взять папку `TestSites — копия` и настроить парсинг документов и интеграцию с Leopold так же, не ломая текущий бэкенд.

**Результат:**
- `core/doc_reader.py` + `core/table_format.py`: таблицы Word → `TABLE_N_START` / `COLUMNS` / `ROW_k` / `TABLE_BLOCK_*` в порядке документа; заголовки Word по-прежнему `##` для section parser
- Промпты генерации знают, что один блок `TABLE_N_*` — одна таблица (строки = шаги)
- `integrations/leopold_native.py`: тело запроса как в TestSites (`chat.model`, `system_prompt`, `contents`, `max_new_tokens`), текст ответа из `response` / `text` / `choices`
- `AI_PROVIDER=leopold` сначала читает `LEOPOLD_TOKEN` + `LEOPOLD_API_URL`, и только если их нет — `QA_ASISTANT_API_TOKEN` + `QA_ASISTANT_API_URL` (эти имена в `.env` ещё заняты Ollama)
- `AI_PROVIDER=ollama` остаётся OpenAI-совместимым клиентом
- Контракт `POST /api/documents/upload` и `POST /api/runs/<id>/generate` не менялся
- Pytest: doc reader, AI client, section parser, upload, generate — **35 passed**
- Следом ([#48](https://github.com/Sintik1/Qa_Asistant/issues/48)): те же контракты в автотестах — upload/секция держат `TABLE_*`, generate шлёт их в промпт, `LeopoldNativeClient` отдаёт CSV из `response`, RAG-чат цитирует строку таблицы. UI: Vitest `ChatPage` **9 passed** (документ, кейсы, цитаты, статус RAG). Выборка pytest **55 passed**. Индекс RAG ставит `has_table`, если в чанке есть `TABLE_`
- Не переносилось: learning/assessment/logs из `app.py` TestSites; OLE `.doc` без конвертера по-прежнему `CORRUPT_FILE`

**Как включить Leopold:** в `.env` поставить `AI_PROVIDER=leopold`, `LEOPOLD_API_URL` и `LEOPOLD_TOKEN`, перезапустить Flask. Скачивание CSV по-прежнему собирается на фронте из сохранённых кейсов.

---

### 5.14. Confluence → RAG ([#49](https://github.com/Sintik1/Qa_Asistant/issues/49))

**Промпт:** попробовать, что нужно, чтобы RAG работал по пространству Confluence.

**Результат:** страницы пространства индексируются в существующие `document_chunks` пользователя, который вызвал синхронизацию. `POST /api/rag/confluence/sync`. Версия страницы в `storage_path` (`confluence/{space}/{id}@v{n}`): та же версия не пересчитывается. Цитата чата может содержать `url`. UI: кнопка на `/chat`. Секреты: `CONFLUENCE_BASE_URL`, `CONFLUENCE_EMAIL` (Cloud), `CONFLUENCE_API_TOKEN`, `CONFLUENCE_SPACE_KEY`. Инструкция: `docs/RAG_USAGE.md` §3.5. Pytest синхронизации без сети — зелёный. Вложения и общий индекс команды не входят в этот шаг.

Живой прогон 2026-11-25: пространство `~712020…` (сайт `vsentyakov.atlassian.net`), 3 страницы, 5 чанков. Индекс записан пользователю Demo Reviewer (`d13aec3f-60c3-456f-9448-2e351251fb37`), потому что обход идёт от сервера без JWT, а случайный bypass-uuid не проходит внешний ключ `profiles`. Ключ `sb_secret_…` отправляется и в `apikey`, иначе PostgREST отвечает 401.

---

### 5.15. Переключатель Leopold ↔ локальная Ollama ([#50](https://github.com/Sintik1/Qa_Asistant/issues/50))

**Промпт:** сделать переключатель с Leopold на локалку и сразу включить локальную.

**Результат:**
- `GET /api/ai/provider` и `PUT /api/ai/provider` с телом `{"provider":"ollama"}` или `"leopold"`. Клиент в `app.extensions` пересобирается сразу; `AI_PROVIDER` пишется в `.env`, чтобы следующий запуск Flask не откатился
- Шапка приложения: кнопки «Локально» и «Leopold»
- Leopold больше не берёт тег Ollama из `QA_ASISTANT_MODEL` (имя без `/`). Для Leopold остаётся `Qwen/Qwen2.5-72B-Instruct`, для локальной — `qwen2.5:1.5b`
- Эмбеддинги не переключались: индекс Confluence посчитан `hash`
- Pytest `tests/test_ai_client.py` 11 passed; Vitest переключателя 1 passed
- Стенд 2026-11-25: `.env` `AI_PROVIDER=ollama`, Flask перезапущен на `127.0.0.1:5001`

Пример:

```bash
curl -s -X PUT http://127.0.0.1:5001/api/ai/provider \
  -H 'Content-Type: application/json' \
  -H 'X-User-Id: d13aec3f-60c3-456f-9448-2e351251fb37' \
  -d '{"provider":"ollama"}'
```

### 5.16. Чат: страница по словам вопроса ([#51](https://github.com/Sintik1/Qa_Asistant/issues/51))

**Промпт:** ответ на «Как подключить услугу Домофон» не по странице Confluence «Проект Домофон».

**Причина:** эмбеддинги `hash-v1` не сравнивают смысл. Сходство акции «роутер / рассрочка» было 0.064, страницы домофона — 0.015. Локальная `qwen2.5:1.5b` ответила по верхним чужим фрагментам.

**Результат:** `core/rag_lexical.py`. Чат забирает широкий пул и оставляет фрагменты, где есть основы слов вопроса (заголовок и путь раздела тоже). Если требование совпало, кейсы без этих слов в промпт не попадают. Векторы не пересчитывались. Pytest RAG 27 passed.

Ответ в чате — сам текст фрагмента, слово в слово, как он лежит в индексе страницы. Модель для этого ответа не вызывается: `qwen2.5:1.5b` переписывала шаги и добавляла лишние.

Текст Confluence хранится как Markdown: заголовок `#`, нумерованный список `1.`, жирный `**`. Чат рисует эту разметку (список, заголовок, ссылка), а не сырые символы. Ключ страницы `confluence/{space}/{id}@v{n}+page`: страница индексируется целиком.

Вопрос «куда активатор ходит при подключении SDP» раньше попадал в «Проект Домофон», потому что выбор страницы был правилами в коде.

### 5.17. Модель сама выбирает страницы ([#52](https://github.com/Sintik1/Qa_Asistant/issues/52))

**Промпт:** не хардкодить поиск, пусть ИИ находит подходящие страницы пространства и даёт ответ.

**Результат:** эмбеддинги `nomic-embed-text` (Ollama, 768). Чат берёт ближайшие страницы по вектору и просит модель ответить только по ним, дословно передав список или таблицу выбранной страницы. Вызов чата идёт с температурой 0: при значении по умолчанию `qwen2.5:1.5b` дописывала шаги, которых на странице нет. Если модель назвала страницу и не процитировала ни одной её строки, в ответ подставляется текст этой страницы. Навигационная строка «Назад к списку страниц» в промпт не попадает. Сравнение обрубков слов остаётся только для тестов с `hash`. Ключ синхронизации включает имя модели, поэтому смена эмбеддингов пересобирает те же версии страниц. `EMBEDDING_PROVIDER=ollama`, `EMBEDDING_MODEL=nomic-embed-text`.

Живая проверка после синхронизации 5 страниц: «куда активатор ходит при подключении SDP» — страница «Проект активатора схема связанностей» (0.721), в ответе `активатор->SDP` и `112.000.000:8080`. «Как подключить услугу Домофон» — страница «Проект Домофон» и её нумерованная инструкция из шести пунктов.

### 5.18. Таблица страницы и один источник ([#53](https://github.com/Sintik1/Qa_Asistant/issues/53))

**Промпт:** в чате показать таблицу как в Confluence и не выводить под ответом требования со всех страниц.

**Результат:** HTML-таблица становится Markdown-таблицей (`| … |` и строка `| --- |`). Несколько абзацев в одной ячейке остаются переводами строки. Чат рисует `<table>`. Соседние абзацы страницы не склеиваются в один: каждая строка — отдельный абзац, пустой `<p>` даёт отступ. Модель выбирает страницу, ответ — её текст, в `citations` только эта страница и без повтора текста. Ключ синхронизации заканчивается на `-blocks`, поэтому страницы пересобираются.

### 5.19. Все страницы одного уровня сходства ([#54](https://github.com/Sintik1/Qa_Asistant/issues/54))

**Промпт:** ответ на вопрос про Домофон и заявку на ТО нашёл только Домофон. Нужны все сходства, без списка страниц в коде.

**Результат:** эмбеддинг уже ставит эти две страницы на 0.771 и 0.770. Чат берёт страницы по убыванию сходства и останавливается, когда следующий балл ниже предыдущего больше чем на 0.02. В ответ попадает текст каждой такой страницы и её сходство. «Обзор» (0.731) в эту полосу не входит.

### 5.20. Библиотека промптов и шаблонов — gate ([#55](https://github.com/Sintik1/Qa_Asistant/issues/55))

**Промпт:** написать функции добавления промптов и шаблонов. Сначала предложить, где их хранить. Проверить, что выбранный способ не меняет генерацию, пока пользователь ничего не сохранил и не выбрал.

**Наблюдение:** кнопки на главной выключены. Таблиц библиотеки в Supabase нет. `POST /api/rag/templates` пишет структурированные примеры в `case_chunks` и не показывает именованный список. Поле промпта уже уходит в generate как доп. инструкция. Файл шаблонов на форме в generate не передаётся.

**Результат:** выбран вариант A. Таблицы `user_prompts` и `scenario_templates` с RLS. «Использовать» у промпта заполняет поле. У шаблона текст уходит в generate только если он выбран; пустое поле `template_text` не меняет промпт. Файл шаблонов читается через `POST /api/library/extract-text` и не создаёт документ. Сохранение в библиотеку не пишет в `case_chunks`.

### 5.21. Маркер требований в промпте ([#56](https://github.com/Sintik1/Qa_Asistant/issues/56))

**Промпт:** файл требований не разбирается и не встаёт вместо `*Тут текст требований*`.

**Причина:** выбор файла сохранял только имя. После первой правки текст стал читаться через `POST /api/library/extract-text`, но этот ответ резал любой файл лимитом библиотеки в 20 000 символов и отвечал 422. Маркер в поле оставался.

**Результат:** чтение файла больше не сравнивает длину с лимитом сохранённой строки. Лимит 20 000 остаётся на запись в библиотеку и на `template_text` при generate. Текст требований заменяет `*Тут текст требований*` в поле и ещё раз при генерации, если маркер ещё в тексте. Промпт без маркера не меняется.

Повторная генерация после этой замены: файл прочитан (`extract-text` 200), затем `POST /api/runs/…/generate` ответил 502 `API_UNAVAILABLE` через 491 с. Локальная Ollama `qwen2.5:1.5b` была запущена, лимит одного ответа — 300 с. На экране это то же сообщение, что и при обрыве связи.

---

### 5.22. Leopold `chatMulti`, модель Qwen3 ([#57](https://github.com/Sintik1/Qa_Asistant/issues/57))

**Промпт:** обновить отправку в Leopold на `api/1.0/lleopold/chatMulti` и оставить параметры, которые приложение подставляет.

**Выбран вариант B.** `build_leopold_payload` шлёт контракт `chatMulti`: `user_message` равен тексту требований, он же в `contents[0].text` и `chat_history[0].content`. `system_prompt` и `temperature` те же. `max_new_tokens` = 15000. Файловые поля пустые (`storageKey` `""`, `fileSize` 0, `contentType` `text/plain`). Модель по умолчанию `Qwen/Qwen3-Next-80B-A3B-Instruct-FP8`. Имя с `/` в `QA_ASISTANT_MODEL` по-прежнему заменяет её. Пример OpenAPI (`Сайга`, `Hi`, `string`, 1536 токенов, максимальный `fileSize`) не копируется. URL в `.env`: `https://ai.rt.ru/api/1.0/lleopold/chatMulti`. Ollama не затронута.

Поле промпта с главной страницы доходит до этого user-текста строкой `Доп. промпт: …`. В `chat.system_prompt` остаётся встроенная инструкция QA, не текст из поля. Пустое поле эту строку не добавляет.

---

### 5.23. Страницы Flask вместо React ([#59](https://github.com/Sintik1/Qa_Asistant/issues/59))

**Промпт:** переписать фронт на Jinja2, обычный CSS и встроенный JavaScript, без React, Vue и сборщика.

**Результат:** `app/ui.py` рисует `/login`, `/`, `/chat`, `/logs`, `/settings`. Формы вызывают `DocumentService`, `GenerationService`, `RagService`, `analyze_log_text` и переключатель провайдера. Пароль проверяет Supabase Auth, JWT лежит в сессии Flask. Стили: `static/css/app_nav.css`. `python run.py` поднимает только Flask на порту 5001. JSON API `/api/*` не менялся. Каталог `qa-assistant/` в репозитории остался.

Проверка: `tests/test_ui_pages.py` (4 теста). В браузере неверный пароль отвечает «Неверный email или пароль».

---

### 5.24. Тесты вёрстки страниц Flask ([#60](https://github.com/Sintik1/Qa_Asistant/issues/60))

**Промпт:** провести полноценное тестирование новой вёрстки и переписать тесты под неё.

**Результат:** контракт HTML в `tests/test_ui_pages.py` (17 тестов): общая оболочка, формы, сообщения ТЗ, таблица и CSV, экранирование, csrf. Selenium page objects смотрят id шаблонов (`requirements`, `task_name`, `nav-chat`). Фикстура сама поднимает Flask и входит через `GET /e2e-login`, этот адрес есть только в тестовом приложении. `QA_ASSISTANT_BASE_URL` по-прежнему позволяет указать уже запущенный сервер. Прогон: pytest 17, Selenium UI+security 14, в том числе ширина 390px. Меню на узком экране переносится, горизонтальной прокрутки нет.

---

### 5.25. Причина ошибки на странице ([#63](https://github.com/Sintik1/Qa_Asistant/issues/63))

**Промпт:** отображать в интерфейсе возникающие ошибки и их причины.

**Результат:** текст ТЗ остаётся в `error.message`. Рядом пишется `error.cause`: код HTTP и тело ответа, без токенов. Если в теле есть `abort trap` или «built for macOS 14», добавляется пояснение, что установленная Ollama собрана для macOS 14 и не запускается на macOS 13. Страницы входа, генерации, чата, логов и настроек показывают блок «Причина». Адрес вне `/api/` при 404 и необработанном исключении открывает `templates/error.html`. `/api/*` по-прежнему отвечает JSON.

Проверка: `tests/test_ui_pages.py` — чат с `API_UNAVAILABLE` показывает «Причина» и `abort trap`; неизвестный адрес показывает «Ресурс не найден» и путь. `tests/test_rag_unit.py` — HTTP 500 эмбеддинга кладёт в `cause` текст Ollama и пояснение про macOS 14.

---

### 5.26. Фон и блоки промптов ([#64](https://github.com/Sintik1/Qa_Asistant/issues/64))

**Промпт:** верстка не соответствует требованиям, фон не тот, отсутствуют блоки добавления промптов и шаблонов.

**Результат:** фон страницы белый. Шапка — градиент `#7c3aed` → `#f97316`, подпись «Помощник для QA-инженера». На главной карточки «Управление промтами» и «Управление шаблонами»: оранжевая полоса, поля имени и текста, «Сохранить», «Использовать», «Удалить». Запись идёт в те же `prompt_library_service` и `template_library_service`, что и `/api/prompts` с `/api/scenario-templates`. «Использовать» подставляет текст в поле промпта или шаблона.

Проверка: `tests/test_ui_pages.py` (20). В браузере на http://127.0.0.1:5001/ у demo.reviewer видны сохранённые промпты и шаблон «Подключение тарифа».

---

### 5.27. Файл сразу попадает в промпт ([#65](https://github.com/Sintik1/Qa_Asistant/issues/65))

**Промпт:** исправь баг, выбрал файл и он не добавился в промпт.

**Результат:** выбор файла требований или шаблона вызывает `POST /extract-text` в сессии страницы. Ответ содержит готовый `prompt`. Пустое поле заполняется текстом файла. Маркер «*Тут текст требований*» или маркер шаблона заменяется. Если маркера нет, текст добавляется в промпт. Файл шаблона дополнительно попадает в поле «Текст шаблона». Ошибка чтения остаётся на странице.

Проверка: `tests/test_ui_pages.py` и `tests/test_prompt_placeholders.py`. В браузере выбор `crm.md` вставил в промпт `# Requirement` и «Empty prompt gets the file.»

---

### 5.28. Шаблон не затирает промпт ([#66](https://github.com/Sintik1/Qa_Asistant/issues/66))

**Промпт:** при добавлении шаблона в промпт весь промпт затирается.

**Результат:** «Использовать» у шаблона вызывает `POST /apply-template` и не перезагружает страницу. Маркер шаблона заменяется текстом шаблона, остальной промпт остаётся. Если маркера нет, шаблон дописывается в конец. Поле «Текст шаблона» тоже заполняется.

Проверка: промпт «Инструкция / Проверить тариф» после шаблона «1. Открыть карточку» начинается с инструкции и содержит оба текста. Pytest: `tests/test_ui_pages.py`, `tests/test_prompt_placeholders.py` (32).

---

### 5.29. SQLite вместо Supabase на закрытом ПК ([#67](https://github.com/Sintik1/Qa_Asistant/issues/67))

**Промпт:** сделай, чтобы на другой машине работало через SQLite, и смигрируй туда всё из Supabase.

**Результат:** `PERSIST_BACKEND=sqlite` пишет документы, прогоны, кейсы, настройки, промпты, шаблоны и чанки RAG в `data/local.db`. Поиск — косинус в процессе, без pgvector. Вход сверяет пароль в этой базе и не вызывает Supabase Auth. Файлы требований читаются из `uploads/documents`. Leopold остаётся провайдером генерации, если он задан в `.env`. На Mac с доступом к Supabase режим `auto` не менялся.

Выгрузка: `python scripts/migrate_supabase_to_sqlite.py`. На 2026-12-14 в файл попали profiles 4, documents 17, runs 10, test_cases 20, prompts 4, templates 1, document_chunks 54, case_chunks 3. Текст документов скачан для 10 из 17. Пароли Supabase не переносятся: на той машине задают `LOCAL_AUTH_EMAIL` (например `vsentyakov@yandex.ru`) и новый `LOCAL_AUTH_PASSWORD`.

Проверка на копии `data/local.db`: вход `demo.reviewer@qatest.local`, главная показывает 3 промпта и шаблон «Подключение тарифа», CSV прогона из 4 кейсов, чат находит фрагмент «Протоколы собраний», health `persist=sqlite` и провайдер Leopold. Текст есть у 12 документов. У `requirements.md` нет ни файла, ни чанков — восстановить нечего. Страницы Confluence, которые лежали по пути `confluence/…`, записаны в `uploads/documents`, чтобы генерация их читала.

---

## 6. Журнал шагов ДЗ

| Шаг ДЗ | Тема | Issue | Статус | Примечание |
|--------|------|-------|--------|------------|
| — | Workflow: backend_documentation + rules | [#19](https://github.com/Sintik1/Qa_Asistant/issues/19) | in progress | каркас; §12 не отменяет §10–11 и остальные rules |
| 1 | Проектирование БД + миграции | [#20](https://github.com/Sintik1/Qa_Asistant/issues/20) | done (awaiting OK) | Variant **B**; `20260928143000_init_variant_b.sql` |
| 2 | Выбор инфраструктуры | [#21](https://github.com/Sintik1/Qa_Asistant/issues/21) | done (awaiting OK) | **A Supabase**; self-hosted отклонён; VPS не нужен |
| 3 | Развертывание БД + MCP | [#22](https://github.com/Sintik1/Qa_Asistant/issues/22) | done (awaiting OK) | project `revyywfeeqdmlgrbakpj`; schema + buckets |
| 4 | API (≥3 CRUD) | [#23](https://github.com/Sintik1/Qa_Asistant/issues/23) | done (awaiting OK) | Hybrid **C**; Ollama 1.5b + Leopold |
| 4b | Тест endpoints + Ollama | [#24](https://github.com/Sintik1/Qa_Asistant/issues/24) | done | Pytest **16/16**; live **17/17** PASS; `docs/API_LIVE_TEST_REPORT.md` |
| 5 | Безопасность (Auth, RLS, CORS) | [#25](https://github.com/Sintik1/Qa_Asistant/issues/25) | done (awaiting OK) | Supabase Auth + JWT middleware + Storage RLS; pytest auth **10**; vitest **71** |
| 6 | Интеграция Frontend | [#26](https://github.com/Sintik1/Qa_Asistant/issues/26) | done (awaiting OK) | **B**: FE `src/api` + hooks; `POST …/generate`; pytest **24**; §4.4 |
| 7 | Ошибки и логирование | [#27](https://github.com/Sintik1/Qa_Asistant/issues/27) | done (awaiting OK) | **B**: JSON logs + FE UX + analyze-logs; pytest logging **11** |
| 7b | Extract PDF/DOCX/DOC | [#28](https://github.com/Sintik1/Qa_Asistant/issues/28) | done (awaiting OK) | **B**: `POST /api/documents/upload` + doc_reader + Storage/local |
| 8 | Full QA: API + UI happy path | [#29](https://github.com/Sintik1/Qa_Asistant/issues/29) | done (awaiting OK) | live **23/23**; UI PASS; pytest **59**; §5.9 |
| 8b | FE Auth page on | [#29](https://github.com/Sintik1/Qa_Asistant/issues/29) | done | `VITE_SUPABASE_*` в `.env.local` → `/auth` |
| 8c | Auth UI без вкладок | [#30](https://github.com/Sintik1/Qa_Asistant/issues/30) | done (awaiting OK) | `AuthLayout` отдельно; после login → `AppLayout` |
| 8d | DB persistence signup+happy path | [#31](https://github.com/Sintik1/Qa_Asistant/issues/31) | done (awaiting OK) | PostgREST; autonomous API+UI PASS; user docs=2 runs=2 cases=10 |
| 8e | Единый отчёт Full QA | [#32](https://github.com/Sintik1/Qa_Asistant/issues/32) | done (awaiting OK) | `docs/FULL_QA_REPORT.md` |
| 9 | Оформление сдачи (docs + README) | [#33](https://github.com/Sintik1/Qa_Asistant/issues/33) | done (closed) | `backend_documentation.md` + `README.md` |
| 9b | README для проверяющего | [#34](https://github.com/Sintik1/Qa_Asistant/issues/34) | done (closed) | локальный стенд; деплой не обязателен |
| 9c | Feedback проверяющего | [#35](https://github.com/Sintik1/Qa_Asistant/issues/35) | done (closed) | демо-вход, checklist, bypass, compose UI-only, screencast; `ddd6fcf` |
| — | RAG + section parser | [#36](https://github.com/Sintik1/Qa_Asistant/issues/36) | done (awaiting OK) | pgvector; pytest 31; vitest 3; live smoke memory+Supabase PASS |
| — | RAG verify + autotests | [#36](https://github.com/Sintik1/Qa_Asistant/issues/36) | done (awaiting OK) | user scenarios + `live_rag_smoke.py`; → §5.11 |
| — | RAG project chat page | [#43](https://github.com/Sintik1/Qa_Asistant/issues/43) | done (awaiting OK) | retrieve docs+cases; UI `/chat`; → §5.12 |
| — | Auth Failed to fetch | [#44](https://github.com/Sintik1/Qa_Asistant/issues/44) | done (awaiting Clash DIRECT) | fake-IP `supabase.co` → 240.x; UI hint; не баг ключей |
| — | Unpause + keepalive Auth | [#44](https://github.com/Sintik1/Qa_Asistant/issues/44) | done (awaiting Resume) | project paused NXDOMAIN; `scripts/supabase_keepalive.py` |
| — | Full QA run | [#45](https://github.com/Sintik1/Qa_Asistant/issues/45) | done (awaiting OK) | pytest 124; vitest 92; live AI/JWT gaps; → `docs/FULL_QA_RUN_2026-11-23.md` |
| — | UI tests | [#46](https://github.com/Sintik1/Qa_Asistant/issues/46) | done (awaiting OK) | Vitest 92; Selenium 11 pass, generate timeout; → `docs/UI_TEST_RUN_2026-11-23.md` |
| — | Парсинг TestSites + Leopold | [#47](https://github.com/Sintik1/Qa_Asistant/issues/47) | done (awaiting OK) | `TABLE_*` + native chat; Ollama без изменений; pytest 35; → §5.13 |
| — | Тесты TABLE/Leopold + RAG UI | [#48](https://github.com/Sintik1/Qa_Asistant/issues/48) | done (awaiting OK) | pytest 55; Vitest ChatPage 9; `has_table` для `TABLE_` |
| — | Confluence → RAG | [#49](https://github.com/Sintik1/Qa_Asistant/issues/49) | synced | 3 страницы / 5 чанков у Demo Reviewer; `sb_secret` в заголовке `apikey`; → §5.14 |
| — | Переключатель Leopold ↔ Ollama | [#50](https://github.com/Sintik1/Qa_Asistant/issues/50) | done (awaiting OK) | `PUT /api/ai/provider`; стенд на `ollama`; эмбеддинги hash; → §5.15 |
| — | Чат по словам вопроса | [#51](https://github.com/Sintik1/Qa_Asistant/issues/51) | done (awaiting OK) | дословный текст страницы, без пересказа модели; → §5.16 |
| — | ИИ выбирает страницы | [#52](https://github.com/Sintik1/Qa_Asistant/issues/52) | done (awaiting OK) | `nomic-embed-text`; температура 0; SDP → активатор, Домофон → инструкция; → §5.17 |
| — | Таблица в чате | [#53](https://github.com/Sintik1/Qa_Asistant/issues/53) | done (awaiting OK) | Markdown-таблица, один источник; → §5.18 |
| — | Полоса сходства | [#54](https://github.com/Sintik1/Qa_Asistant/issues/54) | done (awaiting OK) | Домофон и заявка на ТО вместе; → §5.19 |
| — | Библиотека промптов и шаблонов | [#55](https://github.com/Sintik1/Qa_Asistant/issues/55) | done (awaiting OK) | вариант A: `user_prompts` + `scenario_templates`; → §5.20 |
| — | Маркер требований в промпте | [#56](https://github.com/Sintik1/Qa_Asistant/issues/56) | done (awaiting OK) | длинный файл больше не режется лимитом 20 000; → §5.21 |
| — | Leopold chatMulti | [#57](https://github.com/Sintik1/Qa_Asistant/issues/57) | done (awaiting OK) | вариант B: Qwen3 + `user_message`; URL `lleopold/chatMulti`; → §5.22 |
| — | Один скрипт локального запуска | [#58](https://github.com/Sintik1/Qa_Asistant/issues/58) | done (awaiting OK) | `python run.py`: Flask 5001 + Vite 5173; → §2.4 |
| — | Страницы Flask вместо React | [#59](https://github.com/Sintik1/Qa_Asistant/issues/59) | done (awaiting OK) | Jinja2, без npm; `run.py` только Flask; → §5.23 |
| — | Тесты вёрстки Flask | [#60](https://github.com/Sintik1/Qa_Asistant/issues/60) | done (awaiting OK) | pytest 17, Selenium 14, ширина 390px; → §5.24 |
| — | Полный регресс | [#61](https://github.com/Sintik1/Qa_Asistant/issues/61) | done (awaiting OK) | Pytest 191, Vitest 108, build pass; `ruff format` в 5 файлах |
| — | Чат 500 из-за Ollama | [#62](https://github.com/Sintik1/Qa_Asistant/issues/62) | done (awaiting OK) | llama-server macOS 14 на macOS 13; ошибка остаётся на странице |
| — | Причина ошибки в интерфейсе | [#63](https://github.com/Sintik1/Qa_Asistant/issues/63) | done (awaiting OK) | блок «Причина» и `error.cause`; → §5.25 |
| — | Фон и блоки промптов/шаблонов | [#64](https://github.com/Sintik1/Qa_Asistant/issues/64) | done (awaiting OK) | белый фон, градиент шапки, карточки библиотеки; → §5.26 |
| — | Файл не попадает в промпт | [#65](https://github.com/Sintik1/Qa_Asistant/issues/65) | done (awaiting OK) | `POST /extract-text` вставляет текст сразу; → §5.27 |
| — | Шаблон затирает промпт | [#66](https://github.com/Sintik1/Qa_Asistant/issues/66) | done (awaiting OK) | шаблон дописывается в конец или заменяет маркер; → §5.28 |
| — | SQLite для закрытого ПК | [#67](https://github.com/Sintik1/Qa_Asistant/issues/67) | done (awaiting OK) | выгрузка Supabase в `data/local.db`; локальный вход; → §5.29 |
| — | Регресс после SQLite | [#68](https://github.com/Sintik1/Qa_Asistant/issues/68) | done (awaiting OK) | Pytest 192; Vitest/build нет Node |

---

_Последнее обновление: 2026-12-14 — SQLite для закрытого ПК [#67](https://github.com/Sintik1/Qa_Asistant/issues/67)._
