# QA Assistant — Руководство проекта

## 1. Обзор проекта

**QA Assistant** — веб-приложение для автоматизации анализа требований и генерации тест-кейсов с использованием нейросетей.

- **Основная функция**: загрузка документов требований (PDF, DOCX, DOC, Markdown), извлечение текста, анализ содержимого нейросетью ИИ агент и генерация CSV с тест-кейсами.
- **Технологии**: Python 3.14+, Flask, requests, python-docx, pandas, openpyxl.
- **Архитектура**: Монолитное веб-приложение (Flask), модульная структура с интеграцией API, чанкингом, обработкой документов и тестами.
- **Провайдер ИИ**: ИИ агент API (Qwen/Qwen2.5-72B-Instruct), настраиваемый через переменные окружения (`LEOPOLD_TOKEN`, `LEOPOLD_API_URL`).

## 2. Запуск и установка

### Предпосылки

- Python ≥ 3.14 (по требованию проекта).
- Windows или Linux (поддерживается `pywin32` на Windows для обработки legacy `.doc`).
- Доступ к API ИИ агента (токен и URL).

### Установка

```bash
# Установить зависимости
pip install -r requirements.txt

# Создать и настроить .env (см. ниже)
python scripts/setup_env.py
# → отредактируйте .env, добавив свой LEOPOLD_TOKEN

# Запустить
python run_app.py
```

Приложение будет доступно по `http://127.0.0.1:5000`.

### Конфигурация `.env`

Обязательные переменные (в корне проекта):

```env
# API ИИ агент
LEOPOLD_TOKEN=ваш_токен
LEOPOLD_API_URL=https://ai/api/chat
```

Для диагностики чтения `.env` используйте:
```bash
python tools/check_leopold_env.py
```

> **Безопасность**: файл `.env` исключён из репозитория (`.gitignore`). Не коммитьте его в публичные репозитории.

## 3. Структура проекта

```
├── app/                      # Flask-приложение (routes, static, templates)
├── integrations/
│   ├── leopold_config.py    # Загрузка и диагностика .env, get_token()
│   ├── leopold_client.py    # Вызов API Леопольд для тест-кейсов
│   └── leopold_assessment_client.py  # Анализ требований и составление отчётов
├── scripts/
│   ├── setup_env.py         # Шаблон создания .env
│   └── run_app.py           # Обёртка запуска
├── tools/
│   ├── check_leopold_env.py # Диагностика переменных
│   ├── inspect_docx.py      # Инструменты отладки DOCX
│   └── ...
├── tests/
│   ├── fixtures/            # Контрольные документы и ожидания
│   ├── FULL_REGRESSION.md   # Правила регрессионного тестирования
│   └── test_*.py            # Unit/интеграционные тесты
├── uploads/                 # Временные файлы (debug, pending, processed)
├── templates/               # Jinja2-шаблоны (HTML)
├── .env                     # Переменные окружения (gitignore)
├── requirements.txt
├── run_app.py               # Точка входа
└── app.py                   # Основной Flask-модуль
```

## 4. Разработка

### Стандарты кода

- Python: PEP 8 (с акцентом на читаемость и типизацию через `__future__ annotations`).
- Русский язык в пользовательских сообщениях, комментариях.
- Используйте `os.path` для путей к файлам (учёт веток: `.env`, `uploads/debug`, `instance/`).

### Тестирование

- Юнит- и интеграционные тесты в `tests/`.
- Запуск: `python -m pytest tests/`.
- Регрессионный набор: `tests/fixtures/manifest.json` + `FULL_REGRESSION.md`.

### Отладка

- Каждый вызов API сохраняется в `uploads/debug/<uuid>/`.
- Используйте `tools/check_leopold_env.py` для диагностики конфигурации.
- При ошибках API проверьте `leopold_api_request.json` и `leopold_api_response.json`.

### Построение и выгрузка

- Документы обрабатываются вручную через UI (`/requirements-assessment`).
- Готовые отчёты выгружаются в TXT/DOCX/PDF.

## 5. Ключевые концепции

### Чанкинг

- Длинные документы разбиваются на фрагменты (see `chunk_config`, `chunk_processor`, `chunk_planner`).
- Для чанков используется `CHUNK_SYSTEM_PROMPT` (строгий, без выдумывания требований).
- Параметры чанкинга настраиваются через `.env`.

### Формат CSV-ответа

Все тест-кейсы строго по колонкам: `Name, Status, Step, Expected Result`.

- `Status` всегда `"Approved"`.
- Для таблиц: один кейс = одна таблица, проверка строк = подшаги в поле `Step`.
- Если фрагмент не содержит требований — только заголовок CSV (без строк).

### Диагностика конфигурации

Функция `leopold_config_status()` в `leopold_config.py` возвращает метаданные о `.env` (путь, кодировка, наличие токена), **но не возвращает сам токен**.

## 6. Распространённые задачи

### Добавить новый API-вызов

1. Создайте функцию в `integrations/`.
2. Используйте `require_leopold_token()` и `get_leopold_api_url()`.
3. Добавьте отладочные пути (`debug_request_path`, `debug_response_path`).
4. Сохраните запрос/ответ в `uploads/debug/<run_id>/`.

### Обновить промпт для тест-кейсов

Отредактируйте `DEFAULT_SYSTEM_PROMPT` и `CHUNK_SYSTEM_PROMPT` в `leopold_client.py`.

### Проверить загрузку .env

```bash
python tools/check_leopold_env.py
```

Ожидаемый вывод:
- `token_configured: true`
- `config_source: file`

### Работа с legacy .doc (Word 97–2003)

На Windows: `pywin32` конвертирует через COM в `.docx`.
На Linux: используйте `sharepoint-to-text` для извлечения.

## 7. Устранение неполадок

| Проблема | Причина | Решение |
|----------|---------|---------|
| `LEOPOLD_TOKEN не установлен` | Пустой/отсутствующий токен | `python tools/check_leopold_env.py`; добавьте токен в `.env` |
| `504 Gateway Time-out` | Лимит шлюза API | Увеличьте `timeout=(30, 2400)` в `leopold_client.py`, добавьте retry |
| UTF-16 в `.env` (Блокнот Windows) | Некорректная кодировка | Пересохраните `.env` как UTF-8 без BOM |
| `Address already in use` | Занят порт 5000 | Приложение попытается `5001` (автоматически) |
| Тест-кейсы не генерируются | Проблемы с промптом или чанкингом | Проверьте `leopold_api_prompt.txt` в `uploads/debug/` |

## 8. Ссылки и документация

- Flask: https://flask.palletsprojects.com/
- python-docx: https://python-docx.readthedocs.io/
- pandas: https://pandas.pydata.org/docs/
- Леопольд API: ваш внутренний документ или ссылка на API-спецификацию ИИ агента.

## Примечание

- `.continue/rules/CONTINUE.md` загружается Continue автоматически при редактировании проекта.
- Добавьте `.continue/rules/` в `.gitignore`, если не хотите делиться этим файлом.
- Для крупных изменений в API/чанкинге обновляйте `FULL_REGRESSION.md` и `tests/fixtures/manifest.json`.
---  
*QA Assistant © 2026*