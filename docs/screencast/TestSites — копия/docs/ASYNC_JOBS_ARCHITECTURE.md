# Асинхронная обработка задач: целевая архитектура QA Assistant

**Версия:** 2026-06-17  
**Статус:** проектирование (код не реализован)  
**Аудитория:** разработка, DevOps, QA-lead, архитекторы  
**Связанные документы:** `INTEGRATION_ARCHITECTURE.md`, `CHUNKING_DESIGN.md`, `OPERATIONS_MANUAL.md`, `AI_TESTER_ARCHITECTURE.md`

---

## 1. Назначение документа

Зафиксировать **рекомендуемую целевую архитектуру** для сценария:

> QA загружает файл 1 → отправляет на обработку → сразу загружает файл 2, 3… без ожидания завершения предыдущих задач.

Документ описывает:

- разделение web и worker;
- хранение состояния задач;
- очередь без избыточной инфраструктуры на старте;
- соответствие практикам ACID, saga, лёгкому CQRS;
- эволюцию от текущего синхронного `/process` к production-ready решению.

**Не является:** детальным ТЗ на реализацию (схемы таблиц и контракты API v1 — отдельный шаг).

---

## 2. Проблема текущего состояния

Сейчас `POST /process` — **синхронный** HTTP-запрос:

- Flask ждёт завершения всей цепочки (включая чанкинг и N вызовов Leopold);
- UI блокирует форму до ответа (`fetch('/process')` + `submitButton.disabled = true`);
- при нескольких пользователях или больших ТЗ растёт риск таймаутов и перегрузки Leopold;
- `uploads/` на локальном диске не масштабируется на несколько инстансов web.

Чанкинг (`core/chunk_*`) решает проблему **размера одного запроса к Leopold**, но не проблему **параллельных задач от разных пользователей**.

---

## 3. Характеристики домена

| Характеристика | Следствие для архитектуры |
|----------------|---------------------------|
| 1 job = 1–40 вызовов Leopold | Главный bottleneck — **внешний API**, не Flask |
| Время job — минуты | HTTP **не должен** ждать завершения |
| Файлы DOCX + debug-артефакты | Нужно **object storage**, не только `uploads/` |
| Confirm/reject + обучение | Нужна **персистентная модель job/result** |
| Пилот → production | Сразу: idempotency, audit, явная state machine |

**Вывод:** это **оркестрация долгих внешних вызовов**, а не высоконагруженный CRUD.

---

## 4. Рекомендуемое решение (краткий вердикт)

| Решение | Выбор |
|---------|--------|
| Стиль приложения | **Modular monolith** (один репозиторий) |
| Процессы | **Web (stateless)** + **Worker (N реплик)** |
| Источник правды по задачам | **PostgreSQL** |
| Файлы и артефакты | **Object storage** (MinIO / S3) |
| Очередь на старте | **PostgreSQL** (`FOR UPDATE SKIP LOCKED`) |
| Очередь при масштабе | **RabbitMQ + Transactional Outbox** |
| Redis | **Кэш hot-read, rate limit** — опционально, не primary store |
| Микросервисы | **Нет** на этапах 1–3 |
| CQRS | **Лёгкий** (POST command / GET query), без Event Sourcing |

---

## 5. Целевая архитектура

```mermaid
flowchart TB
    subgraph Client
        UI[Browser UI]
    end

    subgraph Web["Web tier — stateless"]
        API[Flask / FastAPI API]
    end

    subgraph App["Application layer — тот же репозиторий"]
        UC[Use cases: CreateJob, GetJob, ConfirmResult]
        DOM[Domain: ProcessJob, ChunkTask]
    end

    subgraph Workers["Worker tier — N процессов"]
        W[Job worker]
        LP[Leopold gateway + rate limiter]
    end

    subgraph Data
        PG[(PostgreSQL)]
        OBJ[(Object storage: MinIO/S3)]
        REDIS[(Redis — опционально)]
    end

    UI -->|POST /jobs| API
    UI -->|GET /jobs/id, SSE| API
    API --> UC
    UC --> PG
    UC --> OBJ
    W -->|claim job| PG
    W --> LP
    W --> OBJ
    W --> PG
    API --> REDIS
    REDIS -.->|cache status| API
```

### 5.1. Роли компонентов

| Компонент | Ответственность |
|-----------|-----------------|
| **Web** | Принять файл, создать job, вернуть `202`, отдавать статус/результат. **Без вызовов Leopold.** |
| **Worker** | Ingest документа, chunk plan, вызовы Leopold, merge, запись результата. |
| **PostgreSQL** | Состояние job, очередь, audit, связь с pending/confirm. |
| **Object storage** | `requirements.docx`, `processed.csv`, `debug/*`. |
| **Redis** (опционально) | Кэш `GET /jobs/{id}`, rate limit Leopold, SSE fan-out. |

### 5.2. Почему не микросервисы на старте

Отдельный микросервис «Leopold-adapter» оправдан только при:

- разных командах и релиз-циклах;
- worker на отдельном железе;
- жёстких квотах Leopold на выделенном пуле.

Иначе достаточно **двух entrypoint'ов одного кода**: `app.py` (web) и `python -m core.job_worker` (worker).

---

## 6. Доменная модель: ProcessJob

Один агрегат — **задача обработки ТЗ**.

```
ProcessJob
  id, run_id, project_id, state, created_by
  input: prompt, files_ref
  progress: chunk_current, chunk_total, message
  output: pending_token, test_cases_ref, processing_info
  errors, warnings, timestamps
```

### 6.1. State machine

```
created → queued → running → completed
                    ↘ failed
                    ↘ cancelled
```

Правила:

- переходы только через доменные методы (`start()`, `complete()`, `fail()`, `cancel()`);
- worker **идемпотентен**: повтор с тем же `job_id` не дублирует вызовы Leopold, если чанк уже обработан.

### 6.2. Идемпотентность чанков

Таблица (или эквивалент):

```
chunk_runs(job_id, chunk_index, status, raw_response_ref, UNIQUE(job_id, chunk_index))
```

Повтор worker'а после сбоя не отправляет второй запрос в Leopold для уже `completed` чанка.

---

## 7. Очередь задач

### 7.1. Этап 1 (рекомендуется для пилота и первого production): PostgreSQL

Worker забирает задачу в транзакции:

```sql
UPDATE process_jobs
SET state = 'running', started_at = now()
WHERE id = (
  SELECT id FROM process_jobs
  WHERE state = 'queued'
  ORDER BY created_at
  FOR UPDATE SKIP LOCKED
  LIMIT 1
)
RETURNING *;
```

**Преимущества:**

- **ACID** для состояния job в одном месте;
- нет второго источника правды (очередь vs БД);
- простая отладка: `SELECT * FROM process_jobs WHERE state = 'running'`;
- достаточно для десятков QA и сотен job/день;
- **не конфликтует** с Redis, если он используется в организации только для кэша.

### 7.2. Этап 2 (enterprise-масштаб): Transactional Outbox + RabbitMQ

Когда: несколько ЦОД, много воркеров, строгие SLA, централизованный RabbitMQ в инфраструктуре.

1. API в **одной транзакции**: `INSERT process_jobs` + `INSERT outbox_events`.
2. Relayer публикует событие в RabbitMQ.
3. Worker потребляет сообщение, обновляет PostgreSQL.

Параметры RabbitMQ:

- durable queue + persistent messages;
- dead-letter queue (DLQ) для failed jobs;
- `prefetch_count=1` на consumer;
- `correlation_id` = `job_id`.

### 7.3. Сравнение вариантов очереди

| Подход | Когда использовать |
|--------|-------------------|
| Файлы (`uploads/jobs/`) | Локальный прототип, 1 разработчик |
| PostgreSQL `SKIP LOCKED` | **Пилот + первый production** |
| RabbitMQ + outbox | Рост нагрузки, несколько воркеров, ops готовы |
| Redis как broker | Возможен, но для долгих job и DLQ чаще предпочитают RabbitMQ |
| Синхронный `/process` | Только dev/regression (`SYNC_PROCESS=1`) |

---

## 8. ACID и согласованность

**Нельзя** обеспечить ACID end-to-end «от кнопки Submit до ответа Leopold». Между БД и Leopold — распределённая система → **eventual consistency** + **saga**.

| Граница | Гарантии |
|---------|----------|
| Создание job (метаданные + ссылка на файл) | **ACID** в PostgreSQL |
| Загрузка файла в object storage | Upload → затем `state=queued` или двухфазная отметка |
| Один чанк → Leopold | **At-least-once** + идемпотентность по `(job_id, chunk_index)` |
| Весь job (N чанков) | **Saga**: частичный успех → `completed` + `warnings` (как в `chunk_merge` сейчас) |
| Confirm → learning | **ACID** в хранилище примеров |

Доставка сообщений в брокере: обычно **at-least-once**; **exactly-once** end-to-end без 2PC не требуется.

---

## 9. CQRS

### 9.1. Что применять (лёгкий CQRS — достаточно)

| Command (write) | Query (read) |
|-----------------|--------------|
| `POST /jobs` — создать задачу | `GET /jobs/{id}` — статус |
| `POST /jobs/{id}/cancel` | `GET /jobs/{id}/result` — preview |
| `POST /jobs/{id}/confirm` | `GET /jobs` — список задач пользователя |

Команда возвращает `{ job_id, run_id }`, не CSV. Чтение — отдельными GET; статус можно кэшировать в Redis на 1–5 секунд.

### 9.2. Что не применять на старте

- Event Sourcing как единственный источник правды;
- отдельная read-БД с проекциями;
- микросервис «GenerationService» отдельно от «FeedbackService».

Полный CQRS окупается при тяжёлой аналитике и множестве read-моделей в реальном времени.

---

## 10. API (целевой контракт v1)

```
POST   /api/v1/jobs              → 202 { job_id, run_id }
GET    /api/v1/jobs/{id}         → { state, progress, message, processing }
GET    /api/v1/jobs/{id}/result  → 200 только если state=completed
GET    /api/v1/jobs/{id}/events  → SSE (прогресс чанков)
POST   /api/v1/jobs/{id}/cancel  → 202 (только queued)
POST   /api/v1/jobs/{id}/confirm → как текущий confirm-result
GET    /api/v1/jobs              → список активных/недавних задач
```

Дополнительно:

- заголовок `Idempotency-Key` на `POST /jobs` — защита от двойного клика;
- `POST /process?sync=1` — legacy-синхронный режим для регресса (опционально).

### 10.1. UX в UI

```
┌─ Очередь обработки ─────────────────────────────────────┐
│ ✓ ТЗ_маршрутизация.docx    готово      [Просмотр]      │
│ ⟳ ТЗ_график.docx           чанк 4/12                    │
│ ⏳ ТЗ_отмена.docx           в очереди (#2)               │
└────────────────────────────────────────────────────────┘

[Форма загрузки — всегда активна]
```

- после submit форма **не блокируется**;
- polling каждые 2–3 с или SSE;
- несколько готовых результатов — не один `lastResultToken`.

---

## 11. Leopold gateway (обязательный слой worker)

```mermaid
flowchart LR
    W[Worker] --> G[Leopold gateway]
    G --> S[Semaphore: max N inflight]
    G --> R[Rate limit req/min]
    G --> CB[Circuit breaker]
    G --> RT[Retry + backoff]
    G --> L[Leopold API]
```

| Механизм | Назначение |
|----------|------------|
| Global semaphore | Лимит параллельных запросов к Leopold **на кластер** |
| Rate limit | Защита токена от бана |
| Retry + backoff | На уровне **чанка**, не всего job |
| Circuit breaker | При серии 5xx — пауза очереди |
| Timeout per chunk | Как сейчас `is_gateway_timeout_error` |

`JOB_MAX_CONCURRENT` — лимит **одновременных job** на кластере (рекомендуется 1–2 на старте).

---

## 12. Хранение файлов

| Тип данных | Текущее | Целевое |
|------------|---------|---------|
| Входной DOCX | `uploads/<filename>` | `s3://bucket/jobs/{job_id}/input.docx` |
| Debug | `uploads/debug/<run_id>/` | `s3://bucket/jobs/{job_id}/debug/` |
| Результат CSV | `uploads/last_processed_test_cases.csv` | `s3://.../jobs/{job_id}/result.csv` |
| Pending до confirm | `uploads/pending/<token>.json` | PostgreSQL + ссылка на артефакт |
| Learning | `data/*.json` | PostgreSQL или JSON до появления multi-user auth |

Локальный диск web-контейнера — не shared storage между репликами.

---

## 13. Деплой

```yaml
# docker-compose (целевой срез)
services:
  api:       # gunicorn, 2–4 workers, stateless
  worker:    # 1–3 replicas, scale by queue depth
  postgres:
  minio:     # или корпоративный S3
  redis:     # опционально: cache + rate limit
```

| Правило | |
|---------|--|
| Долгий `/process` в gunicorn worker | **Запрещено** в production |
| Worker как отдельный сервис | **Обязательно** |
| `threaded=True` Flask для job | **Не использовать** как основу |

---

## 14. Observability

- `job_id` + `run_id` + `trace_id` во всех логах worker и web;
- метрики: `jobs_queued`, `jobs_running`, `job_duration_seconds`, `leopold_errors_total`, `chunks_per_job`;
- алерты: depth очереди > N, доля `failed` > порога;
- debug-артефакты привязаны к `job_id`, не к глобальному `last_ai_response.txt`.

---

## 15. Связь с текущим кодом

| Существующий модуль | Роль в async-архитектуре |
|---------------------|--------------------------|
| `core/chunk_planner.py` | Вызывается из worker при старте job |
| `core/chunk_processor.py` | Цикл чанков + callback `on_progress` → обновление `process_jobs` |
| `core/chunk_merge.py` | Merge AI + table-driven после всех чанков |
| `core/table_engine.py` | Table-driven кейсы до/после AI |
| `integrations/leopold_client.py` | За Leopold gateway |
| `app.py` `process_documents` | Рефакторинг → `core/process_pipeline.run_process_job()` |

Чанкинг остаётся **внутри одного job**; async-слой оркестрирует **много job** параллельно.

---

## 16. План миграции

| Фаза | Содержание | Результат |
|------|------------|-----------|
| **0** | Вынести `run_process_job()` из `process_documents` | Тестируемая pipeline без смены API |
| **1** | PostgreSQL `process_jobs` + worker process | Async без брокера сообщений |
| **2** | API `/api/v1/jobs`, UI-очередь, polling/SSE | QA шлёт несколько файлов подряд |
| **3** | Object storage вместо shared `uploads/` для job | Горизонтальное масштабирование web |
| **4** | Redis: cache статуса + Leopold rate limiter | Стабильность под пиками |
| **5** | Transactional outbox + RabbitMQ | Enterprise-масштаб |

Каждая фаза — отдельный релиз. Флаг `ASYNC_JOBS_ENABLED=0` — откат к синхронному `/process`.

### 16.1. Оценка трудозатрат (ориентир)

| Фаза | Срок |
|------|------|
| 0 + 1 | 3–5 дней |
| 2 (API + UI) | 2–3 дня |
| 3 (object storage) | 2–3 дня |
| 4 (Redis) | 1–2 дня |
| 5 (RabbitMQ) | 3–5 дней |

---

## 17. Переменные окружения (планируемые)

| Переменная | Default | Назначение |
|------------|---------|------------|
| `ASYNC_JOBS_ENABLED` | `0` | Включить async API |
| `DATABASE_URL` | — | PostgreSQL |
| `JOB_MAX_CONCURRENT` | `1` | Параллельных job на кластер |
| `JOB_QUEUE_MAX` | `20` | Макс. задач в очереди |
| `JOB_RETENTION_DAYS` | `7` | Удаление старых completed/failed |
| `JOB_POLL_INTERVAL_SEC` | `2` | Интервал опроса worker |
| `S3_ENDPOINT` / `S3_BUCKET` | — | Object storage |
| `REDIS_URL` | — | Кэш (опционально) |
| `LEOPOLD_MAX_INFLIGHT` | `2` | Параллельных запросов к Leopold |
| `SYNC_PROCESS` | `0` | Синхронный legacy `/process` |

Существующие `CHUNKING_*` остаются без изменений.

---

## 18. Антипаттерны

| Антипаттерн | Почему плохо |
|-------------|--------------|
| Микросервис на каждый чанк | Сетевой overhead, сложная saga |
| RabbitMQ без PostgreSQL state | Потеря связи «сообщение ↔ job» |
| Thread в Flask вместо worker | Рестарт = потеря in-flight задач |
| Redis как единственное хранилище job | Нет audit, слабая модель восстановления |
| Полный CQRS + Event Sourcing сразу | Месяцы без выгоды для QA-пилота |
| Неограниченный параллелизм к Leopold | 504, деградация для всех пользователей |
| Один `lastResultToken` в UI | Не поддерживает несколько параллельных job |

---

## 19. Критерии приёмки (целевые)

1. QA отправил 3 файла подряд — все три в списке задач, форма не блокируется.
2. Прогресс чанков отображается для большого ТЗ.
3. По готовности — независимый preview и confirm для каждого job.
4. Рестарт worker не создаёт дубликатов вызовов Leopold (идемпотентность чанков).
5. `ASYNC_JOBS_ENABLED=0` — регресс TC по синхронному flow проходит.
6. При `JOB_MAX_CONCURRENT=1` задачи выполняются предсказуемо, без перегрузки Leopold.

---

## 20. Сводная таблица архитектурных решений

| Вопрос | Рекомендация |
|--------|--------------|
| Синхронный `/process` в production | Убрать; оставить dev-флаг |
| Микросервисы | Нет на этапах 1–3 |
| Очередь (старт) | PostgreSQL |
| Очередь (масштаб) | RabbitMQ + transactional outbox |
| ACID | PostgreSQL для job; с Leopold — saga + idempotency |
| CQRS | Лёгкий; без event sourcing |
| Redis | Кэш и rate limit; не primary job store |
| Файлы | Object storage |
| Главный паттерн | **Job orchestration** |

---

## 21. Открытые вопросы (на согласование)

| # | Вопрос | Варианты |
|---|--------|----------|
| 1 | PostgreSQL: отдельный инстанс или корпоративный кластер? | Dev: контейнер; prod: DBA |
| 2 | Object storage: MinIO в compose или корпоративный S3? | |
| 3 | Auth: привязка job к user_id при появлении SSO? | |
| 4 | Предоценка (`/requirements-assessment`): тот же async pipeline? | Фаза 2+ |
| 5 | Момент перехода на RabbitMQ | Метрика: queue wait p95 > X мин |

---

*Документ актуален на 2026-06-17. При реализации обновляйте `changes/CHANGES_*.md` и раздел roadmap в `INTEGRATION_ARCHITECTURE.md`.*
