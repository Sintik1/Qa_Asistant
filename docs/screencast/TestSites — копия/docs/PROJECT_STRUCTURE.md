# Структура проекта TestSites

> Актуально после реорганизации файлов (2026-06-08).

## Дерево каталогов

```
TestSites/
├── app.py                  # Flask-приложение, все HTTP-эндпоинты
├── requirements.txt        # Python-зависимости
├── Dockerfile              # Образ контейнера
├── docker-compose.yml      # Локальный деплой
├── README.md               # Быстрый старт
│
├── core/                   # Бизнес-логика (без Flask)
│   ├── parse_engine.py     # Парсинг ответа ИИ → тест-кейсы
│   ├── table_engine.py     # Табличные требования → шаги
│   ├── doc_reader.py       # Чтение .docx/.doc
│   ├── csv_writer.py       # Генерация CSV
│   └── prompt_builder.py   # Smart prompt (few-shot, anti-examples)
│
├── integrations/           # Внешние сервисы
│   └── leopold_client.py   # Leopold API
│
├── templates/              # HTML-шаблоны (UI)
│   ├── login.html
│   ├── register.html
│   ├── index.html          # Написание тест-кейсов
│   ├── requirements_assessment.html
│   └── partials/app_nav.html
│
├── data/                   # JSON-хранилища (персистентные данные)
│   ├── prompts.json
│   ├── templates_library.json
│   ├── learning_examples.json
│   ├── anti_examples.json
│   ├── feedback.json
│   ├── project_contexts.json
│   └── learning_report.json
│
├── uploads/                # Runtime: загрузки, debug, pending-токены
│   ├── pending/            # Временные результаты до confirm/reject
│   └── debug/<run_id>/     # Артефакты per-run
│
├── tests/                  # Автотесты (pytest)
│   ├── test_api_smoke.py
│   ├── test_api_error_contract.py
│   ├── test_csv_parser_golden.py
│   └── fixtures/
│
├── tools/                  # Утилиты разработки/QA
│   ├── check_fixture_manifest.py
│   ├── make_qa_test_xlsx.py
│   └── inspect_docx.py
│
├── scripts/                # Скрипты запуска и установки
│   ├── run_app.py
│   ├── run.py
│   ├── setup_env.py
│   ├── update_env.py
│   ├── install_dependencies.ps1
│   └── install_dependencies.bat
│
└── docs/                   # Документация
    ├── PROJECT_STRUCTURE.md   # Этот файл
    ├── PROJECT_DOC.md         # Архитектура и flow
    ├── INTEGRATION_ARCHITECTURE.md  # Полная интеграционная схема
    ├── HIGH_LEVEL_DESIGN.md       # HLD: требования, архитектура, матрица тестов
    ├── HIGH_LEVEL_DESIGN.md     # HLD: требования, фичи, трассировка на тесты
    ├── OPERATIONS_MANUAL.md       # Инструкция по эксплуатации
    ├── MVP_PRODUCT_PRESENTATION.md # MVP: демо, метрики, ROI
    ├── PROJECT_SUMMARY.md     # Краткое описание
    ├── CHUNKING_DESIGN.md     # Дизайн чанкинга
    ├── ASYNC_JOBS_ARCHITECTURE.md  # Async job: web+worker, PostgreSQL, roadmap
    ├── STATUS.md              # Текущий статус разработки
    ├── IMPLEMENTATION_PLAN.md # План реализации
    ├── AI_TESTER_ARCHITECTURE.md
    ├── QA_TEST_PLAN.md
    ├── MANUAL_REGRESSION_B.md
    ├── CHANGES_2026-05-07.md
    ├── DOCKER_DEPLOYMENT.md
    └── TROUBLESHOOTING.md
```

## Где что искать

| Задача | Файл/папка |
|--------|------------|
| Интеграционная схема (все API и потоки) | `docs/INTEGRATION_ARCHITECTURE.md` |
| HLD, требования, покрытие тестами | `docs/HIGH_LEVEL_DESIGN.md` |
| HLD, требования, матрица фич → тест-кейсы | `docs/HIGH_LEVEL_DESIGN.md` |
| Эксплуатация, установка, troubleshooting | `docs/OPERATIONS_MANUAL.md` |
| MVP-презентация, ROI, демо-сценарий | `docs/MVP_PRODUCT_PRESENTATION.md` |
| Добавить API-эндпоинт | `app.py` |
| Изменить парсинг CSV от ИИ | `core/parse_engine.py` |
| Логика таблиц в требованиях | `core/table_engine.py` |
| Чтение Word-документов | `core/doc_reader.py` |
| Few-shot / smart prompt | `core/prompt_builder.py` |
| Вызов Leopold API | `integrations/leopold_client.py` |
| UI формы обработки | `templates/index.html` |
| Логин/регистрация (MVP) | `templates/login.html`, `register.html` |
| Сохранённые промты | `data/prompts.json` |
| Примеры обучения | `data/learning_examples.json` |
| Автотесты | `tests/` |

## Ключевые HTTP-маршруты

| Метод | Путь | Назначение |
|-------|------|------------|
| GET | `/` | Редirect → `/login` |
| GET | `/login`, `/register` | MVP авторизация (UI) |
| GET | `/process-ui` | Написание тест-кейсов (текущий функционал) |
| GET | `/requirements-assessment` | Предоценка требований (MVP-заглушка) |
| POST | `/process` | Генерация тест-кейсов |
| POST | `/confirm-result/<token>` | Подтверждение + обучение |
| POST | `/reject-result/<token>` | Отклонение + anti-example |
| GET | `/download-result/<token>` | Скачать CSV |
| POST | `/api/register` | Прокси регистрации |
| GET | `/health` | Healthcheck |
