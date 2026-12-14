# AI_Tester: целевая архитектура на базе текущего проекта

## Цель
Построить платформу автономного тестирования, которая:
- генерирует тесты из требований и изменений;
- запускает UI/API регресс автоматически;
- учится на результатах прогонов и фидбеке QA;
- снижает ручной регресс и подготовку тестовых данных.

Этот документ описывает, как эволюционировать текущий `TestSites` (Flask + prompt engine + feedback loop) в продукт `AI_Tester` без переписывания с нуля.

## Что уже есть в проекте (готовый фундамент)
- Генерация тест-кейсов из документов через Leopold.
- Prompt engine: examples, anti-examples, project context, quality check.
- Контур обратной связи: `OK/Not OK`, `learning_examples.json`, `anti_examples.json`, `feedback.json`.
- Предпросмотр, подтверждение результата, выгрузка CSV.
- Docker-обертка и `/health`.

## Целевая модульная схема

### 1. Ingestion & Change Intelligence
Назначение: собрать входные данные и понять, что изменилось.
- Источники: requirements (`.docx/.doc`), git diff, changelog, API spec, bug history.
- Результат: `change_set` + `risk_profile`.
- Технологии:
  - старт: Python + git diff parser + rule-based impact;
  - развитие: кластеризация изменений и ML-ранжирование.

### 2. Prompt & Test Design Engine (из текущего проекта)
Назначение: спроектировать тесты с учетом контекста проекта.
- Основа: текущий `build_smart_prompt_engine`, quality checker, few-shot.
- Результат:
  - структурированные test cases;
  - тест-дизайн по рискам (smoke/regression/deep).

### 3. Test Code Generator
Назначение: конвертировать test cases в исполняемые тесты.
- Генерация:
  - `pytest + playwright` для UI;
  - `pytest + requests/httpx` для API.
- Формат: тестовые файлы + данные/фикстуры.
- Результат: артефакт `test_bundle`.

### 4. Execution Orchestrator
Назначение: запускать тесты в изолированной среде.
- Вход: `test_bundle`, env, target URL, credentials.
- Выход:
  - pass/fail;
  - trace/video/screenshot/network logs;
  - отчет (json/html/allure).
- Технологии:
  - старт: Docker worker + subprocess;
  - развитие: очередь задач (Redis/RQ or Celery).

### 5. UI Understanding Agent
Назначение: повысить устойчивость автотестов при изменениях UI.
- V1 (рекомендуется): DOM-first (role/label/text selectors, fallback rules).
- V2: CV fallback (YOLOv8 + скриншоты), когда DOM нестабилен.
- Результат: семантическая карта элементов + self-healing selector hints.

### 6. Bug Intelligence
Назначение: автоматически формировать качественный баг-репорт.
- Вход: упавший тест + артефакты + шаги.
- Выход: шаблон дефекта и опционально автосоздание тикета в Jira.
- Поля: steps to reproduce, actual/expected, environment, attachments.

### 7. Learning & Prioritization Engine
Назначение: обучаться на результатах и улучшать качество/скорость.
- Данные:
  - подтвержденные кейсы (`learning_examples`);
  - отклоненные (`anti_examples`);
  - фактические падения по релизам;
  - flaky статистика.
- Решения:
  - приоритизация тестов по риску;
  - адаптация prompt blocks;
  - рекомендации по пробелам покрытия.

## Предлагаемая структура репозитория

```text
testsites/
  app/
    api/
      routes_process.py
      routes_feedback.py
      routes_templates.py
      routes_health.py
    core/
      prompt_engine.py
      parse_engine.py
      learning_engine.py
      table_engine.py
    ingestion/
      doc_reader.py
      diff_reader.py
      change_classifier.py
    generation/
      testcase_generator.py
      playwright_codegen.py
      api_codegen.py
    execution/
      runner.py
      artifact_collector.py
      report_builder.py
    integrations/
      leopold_client.py
      jira_client.py
      figma_client.py
      cicd_client.py
    storage/
      repositories.py
      migrations/
    ui_agent/
      dom_mapper.py
      cv_detector.py
      self_healing.py
  templates/
  static/
  uploads/
  tests/
  Dockerfile
  docker-compose.yml
```

## Рекомендуемая дорожная карта внедрения

### Этап 1: Productized MVP (2-4 недели)
- Вынести монолитный `app.py` в модули `core/api/integrations`.
- Добавить генерацию Playwright + Pytest из существующих test cases.
- Реализовать отдельный endpoint: `POST /run-generated-tests`.
- Сохранять артефакты запуска и базовый отчет.

### Этап 2: Автономный регресс (4-8 недель)
- Добавить impact-анализ на основе change_set.
- Ввести risk-based селектор: smoke/regression/deep.
- Интеграция с CI/CD: запуск в pipeline, публикация отчета.
- Jira integration для автозаведения дефектов.

### Этап 3: Adaptive Agent (8+ недель)
- DOM self-healing для селекторов.
- CV fallback через YOLOv8 (если DOM-сигналы недостаточны).
- Приоритизация на основе истории падений/флаков.
- Полуавтономные "хаотичные" сценарии с безопасными ограничениями.

## API-контракты (минимум для старта)

- `POST /process`  
  Генерация кейсов из требований (уже есть, сохраняем совместимость).

- `POST /run-generated-tests`  
  Вход: `token|test_cases|target_url|env`.  
  Выход: `run_id`, статус, ссылки на артефакты.

- `GET /run-status/<run_id>`  
  Текущий статус и краткая статистика.

- `GET /run-report/<run_id>`  
  Полный отчет, падения, рекомендации.

- `POST /create-jira-issues/<run_id>`  
  Автогенерация баг-тикетов по падениям.

## Технологический стек (практичный)

- Backend: Python 3.11+, Flask/FastAPI.
- UI Automation: Playwright + Pytest.
- Queue/Workers: Redis + RQ/Celery.
- Storage:
  - MVP: JSON + файловые артефакты;
  - production: PostgreSQL + object storage (S3/MinIO).
- ML/NLP:
  - текущий Leopold prompt engine;
  - при необходимости LLM abstraction layer (провайдер-agnostic).
- CV (этапно): YOLOv8n + OpenCV.

## Что важно учесть заранее

- Безопасность:
  - секреты в `.env`/vault, маскирование в логах;
  - sandbox для запуска автотестов.
- Наблюдаемость:
  - run-id во всех логах, метрики времени и стабильности;
  - трекинг flaky tests.
- Качество:
  - deterministic test data fixtures;
  - idempotent сценарии и cleanup after run.

## Критерии успеха

- Снижение времени ручного регресса минимум на 30%.
- Автопокрытие критических потоков (smoke) > 80%.
- Время получения отчета по релизу < 30 минут.
- Доля релевантных автосозданных багов > 70%.

## Как начать прямо сейчас в текущем репо

1) Оставить существующий `/process` как генератор test cases.  
2) Добавить модуль `execution/runner.py` и endpoint `/run-generated-tests`.  
3) На основе `test_cases` генерировать `.spec.py` (Playwright + pytest).  
4) Сохранять артефакты запуска в `uploads/runs/<run_id>/`.  
5) Добавить экран "Прогоны" в `templates/index.html`.

Это даст первый рабочий AI_Tester MVP, а не только генератор CSV.
