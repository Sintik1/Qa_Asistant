# Инструкция по эксплуатации QA Assistant (TestSites)

**Версия:** 2026-06-17  
**Аудитория:** QA-инженеры, администраторы, DevOps  
**Связанные документы:** `INTEGRATION_ARCHITECTURE.md`, `DOCKER_DEPLOYMENT.md`, `TROUBLESHOOTING.md`

---

## 1. Назначение и роли

| Роль | Задачи |
|------|--------|
| **QA-инженер** | Загрузка ТЗ, генерация CSV, импорт в Zephyr, feedback OK/Not OK |
| **QA-lead** | Настройка промтов, шаблонов, контекста проекта, регресс |
| **Администратор** | Установка, `.env`, мониторинг `/health`, бэкап `data/` |
| **DevOps** | Docker/K8s, сеть до Leopold API, volumes |

---

## 2. Системные требования

| Компонент | Минимум | Рекомендуется |
|-----------|---------|---------------|
| ОС | Windows 10+, Linux, macOS | Windows Server / Linux VM |
| Python | 3.10+ | 3.11 |
| RAM | 2 GB | 4 GB+ |
| Диск | 1 GB свободно | 5 GB (логи + uploads) |
| Сеть | Доступ к `LEOPOLD_API_URL` | HTTPS без прокси-блокировок |

**Не требуется:** LibreOffice (чтение `.doc` через `sharepoint-to-text`).

---

## 3. Установка и первый запуск

### 3.1. Локально (Windows / Linux)

```bash
# 1. Клонировать / распаковать проект
cd TestSites

# 2. Установить зависимости
pip install -r requirements.txt

# 3. Создать .env
# LEOPOLD_TOKEN=ваш_токен
# LEOPOLD_API_URL=https://ai/api/chat   # при необходимости

# 4. Запуск
python app.py
# или
python scripts/run_app.py
```

Открыть: **http://localhost:5000**

### 3.2. Docker

```bash
docker compose up --build -d
docker compose logs -f
curl http://localhost:5000/health
```

Подробно: `docs/DOCKER_DEPLOYMENT.md`.

### 3.3. Проверка готовности

```bash
curl http://127.0.0.1:5000/health
```

Ожидаемый ответ:

```json
{
  "status": "ok",
  "doc_reader": { "available": true, "package": "sharepoint-to-text" }
}
```

Если `doc_reader.available: false` — `.doc` недоступен; `.docx` работает. Выполните `pip install -r requirements.txt`.

---

## 4. Конфигурация

### 4.1. Обязательные параметры

| Параметр | Файл | Описание |
|----------|------|----------|
| `LEOPOLD_TOKEN` | `.env` | Токен Leopold API |

Без токена `/process` и предоценка вернут ошибку конфигурации.

### 4.2. Чанкинг больших ТЗ

```env
CHUNKING_ENABLED=1
CHUNK_SINGLE_MAX=12000
CHUNK_TARGET_CHARS=10000
CHUNK_MIN_CHARS=1500
CHUNK_MAX_COUNT_CAP=40
```

| Значение | Эффект |
|----------|--------|
| `CHUNKING_ENABLED=0` | Весь документ одним запросом (риск таймаута на больших ТЗ) |
| Уменьшить `CHUNK_SINGLE_MAX` | Раньше включается чанкинг |
| Увеличить `CHUNK_MAX_COUNT_CAP` | Больше фрагментов за прогон |

**После изменения `.env` — перезапустить приложение.**

### 4.3. Регистрация (опционально)

```env
REGISTRATION_SERVICE_URL=https://your-auth-service/register
```

Если не задан — регистрация возвращает mock-успех (демо MVP).

---

## 5. Эксплуатация: модуль «Написание тест-кейсов»

### 5.1. Пользовательский сценарий

1. Открыть **http://localhost:5000/process-ui** (или через login → навигация).
2. Выбрать **промт** из списка или ввести свой.
3. Загрузить **файл требований** (`.docx`, `.doc`, `.pdf`, `.txt`, `.md`).
4. Опционально загрузить **файл шаблонов** сценариев.
5. Нажать **«Обработать»**.
6. Дождаться **предпросмотра** в модальном окне.
7. Оценить результат (1–10), при необходимости комментарий.
8. **ОК** → скачивание CSV + сохранение в обучение.  
   **Отмена** → anti-example, CSV не скачивается.

### 5.2. Плейсхолдеры в промте

Текст требований подставляется вместо:

- `*Тут текст требований*`
- `*Тут вставить текстовый формат документа*`
- `<ТУТ БУДЕТ ВСТАВЛЕН ТЕКСТ ДОКУМЕНТА>`
- и других вариантов (регистронезависимо)

Шаблоны — вместо `*Вставить шаблон*`, `*Тут вставить шаблоны сценариев*` и т.д.

Если плейсхолдер не найден — текст **добавляется в конец** промта.

### 5.3. Формат результата (CSV)

| Колонка | Описание |
|---------|----------|
| Name | Название тест-кейса (может содержать `[Раздел]`) |
| Status | Обычно `Approved` |
| Step | Шаг проверки |
| Expected Result | Ожидаемый результат |

- **Разделитель:** `;` (точка с запятой)  
- **Кодировка:** UTF-8 с BOM  
- **Многошаговые кейсы:** первая строка с Name; следующие строки — пустые Name и Status

### 5.4. Импорт в Jira Zephyr Scale

1. Скачать CSV **напрямую** из приложения (без Excel).
2. Zephyr → Import Test Cases → CSV.
3. **CSV Delimiter:** `;` (Semicolon) — **не запятая**.
4. **Row layout:** «Test cases use multiple rows».
5. Сопоставить колонки:
   - Name → Name / Test Summary
   - Status → Status
   - Step → Test Script (Step-by-Step) - Step
   - Expected Result → Test Script (Step-by-Step) - Expected Result

### 5.5. Проверка качества в DevTools

В ответе `POST /process` (Network):

```json
{
  "success": true,
  "token": "...",
  "processing": {
    "mode": "single|chunked|chunked_strict",
    "prose_chars": 45000,
    "chunks_total": 5,
    "chunks_ok": 5,
    "chunks_failed": 0,
    "total_cases": 72,
    "table_driven_cases": 12,
    "warnings": []
  }
}
```

---

## 6. Эксплуатация: модуль «Предоценка требований»

### 6.1. Сценарий

1. Открыть **/requirements-assessment**.
2. Загрузить документ **или** вставить текст вручную.
3. Выбрать язык (auto / ru / en).
4. **«Анализировать»** → предпросмотр (issues, classification, time_estimate).
5. При необходимости правки в форме подтверждения.
6. **Подтвердить** → скачать отчёт.

### 6.2. Форматы выгрузки

```
GET /requirements-assessment/download/<token>?format=txt
GET /requirements-assessment/download/<token>?format=docx
GET /requirements-assessment/download/<token>?format=pdf
GET /requirements-assessment/download/<token>?format=json
```

### 6.3. Черновик формы

Текст и имя файла сохраняются в **sessionStorage** браузера. Кнопка **«Очистить»** сбрасывает черновик.

---

## 7. Управление промтами и шаблонами

### 7.1. Промты

- Сохранение через UI → `data/prompts.json`
- API: `GET /get-prompts`, `POST /save-prompt`, `DELETE /delete-prompt/<id>`

### 7.2. Шаблоны промта

- `data/templates_library.json`
- API: `GET /get-templates`, `POST /save-template`, `DELETE /delete-template/<id>`

### 7.3. Контекст проекта

- `project_id` передаётся в форме `/process` (default: `default`)
- API: `GET /get-project-contexts`, `POST /save-project-context`

Разные `project_id` → разные few-shot и anti-examples.

---

## 8. Обучение и обратная связь

### 8.1. Как работает «обучение»

- **OK** → кейсы в `learning_examples.json` → попадают в few-shot следующих генераций.
- **Not OK** → `anti_examples.json` + комментарий в промпт как «чего избегать».
- **Continual learning cycle** — dedup, отчёт в `learning_report.json`.

### 8.2. Ручной запуск цикла

```bash
curl -X POST http://localhost:5000/run-learning-cycle
curl http://localhost:5000/learning-report
```

---

## 9. Диагностика и логи

### 9.1. Где искать при проблемах

| Симптом | Файл / место |
|---------|--------------|
| Ошибка Leopold | `uploads/last_error.txt` |
| Запрос/ответ API | `uploads/leopold_api_request.json`, `leopold_api_response.json` |
| Сырой ответ ИИ | `uploads/last_ai_response.txt` |
| Финальный CSV | `uploads/last_processed_test_cases.csv` |
| Прогон целиком | `uploads/debug/<run_id>/` |
| Pending до confirm | `uploads/pending/<token>.json` |

### 9.2. Типичные ошибки

| Ошибка | Причина | Действие |
|--------|---------|----------|
| `LEOPOLD_TOKEN не установлен` | Пустой `.env` | Заполнить токен, перезапуск |
| `504 Gateway Timeout` | Большой документ без чанкинга | `CHUNKING_ENABLED=1`, проверить пороги |
| Пустой preview | Битый CSV от Leopold | Смотреть `last_ai_response.txt` |
| `.doc` не читается | Нет sharepoint-to-text | `pip install -r requirements.txt`, `/health` |
| Zephyr не импортирует | Неверный delimiter | Выбрать `;` в мастере импорта |
| Дубли кейсов | Перекрытие чанков | Нормально частично; дедуп по Step |

### 9.3. Автотесты

```bash
python -m pytest tests/ -q
```

Ключевые наборы:

```bash
python -m pytest tests/test_api_smoke.py tests/test_csv_parser_golden.py -q
python -m pytest tests/test_chunk_planner.py tests/test_chunk_merge.py -q
python tests/test_assessment_report.py
python tests/test_doc_legacy_reader.py
```

Регресс-план: `tests/FULL_REGRESSION.md`  
Test IT xlsx: `python tools/make_qa_test_xlsx.py` → `tests/QA_ASSISTANT_TEST_IT.xlsx`

---

## 10. Резервное копирование

**Критичные данные:**

```
data/
  prompts.json
  templates_library.json
  learning_examples.json
  anti_examples.json
  feedback.json
  project_contexts.json
  learning_report.json
uploads/pending/          # необязательно (временные токены)
```

**Рекомендация:** ежедневный бэкап `data/` при активном использовании обучения.

---

## 11. Обновление версии

1. Остановить приложение / контейнер.
2. Бэкап `data/`.
3. `pip install -r requirements.txt` (или `docker compose up --build`).
4. Проверить `/health`.
5. Smoke: `python -m pytest tests/test_api_smoke.py -q`.
6. Ручной прогон малого ТЗ → CSV → импорт в Zephyr.

---

## 12. Безопасность (эксплуатационный минимум)

| Риск | Мера |
|------|------|
| Утечка `LEOPOLD_TOKEN` | `.env` не коммитить; права на файл 600 |
| Загрузка вредоносных файлов | Использовать только доверенные ТЗ; изолированная сеть |
| PII в логах | Периодически очищать `uploads/debug/` |
| Mock-регистрация | Не использовать в production без `REGISTRATION_SERVICE_URL` |

---

## 13. Контакты и эскалация

| Уровень | Действие |
|---------|----------|
| L1 QA | Проверить `.env`, `/health`, логи `uploads/` |
| L2 Dev | pytest, `last_ai_response.txt`, chunk `processing` |
| L3 Infra | Доступность Leopold API, Docker, сеть |

---

## 14. Быстрая шпаргалка команд

```bash
# Запуск
python app.py

# Health
curl http://localhost:5000/health

# Тесты
python -m pytest tests/test_api_smoke.py -q

# Docker
docker compose up -d
docker compose logs -f testsites-app

# Test IT xlsx
python tools/make_qa_test_xlsx.py

# Откат чанкинга (в .env)
CHUNKING_ENABLED=0
```

---

*Документ актуален на 2026-06-17.*
