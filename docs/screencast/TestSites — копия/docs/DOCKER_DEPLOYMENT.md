# Развертывание проекта в Docker

## 1) Предварительные требования

- Установлен Docker Desktop (Windows/Mac) или Docker Engine + Docker Compose (Linux)
- Docker daemon запущен
- В проекте должен быть задан токен `LEOPOLD_TOKEN`

## 2) Подготовка переменных окружения

Создайте файл `.env` в корне проекта (рядом с `docker-compose.yml`):

```env
LEOPOLD_TOKEN=ваш_токен_леопольд
```

> Без `LEOPOLD_TOKEN` приложение не сможет отправлять запросы в API.

## 3) Запуск через Docker Compose (рекомендуется)

В корне проекта выполните:

```bash
docker compose up --build -d
```

Проверка статуса:

```bash
docker compose ps
```

Проверка health-статуса контейнера:

```bash
docker inspect --format='{{.State.Health.Status}}' testsites-app
```

Просмотр логов:

```bash
docker compose logs -f
```

Открыть приложение:

```text
http://localhost:5000
```

Остановка:

```bash
docker compose down
```

## 4) Запуск через Docker (без Compose)

Сборка образа:

```bash
docker build -t testsites-app:latest .
```

Запуск контейнера:

```bash
docker run -d --name testsites-app ^
  -p 5000:5000 ^
  -e LEOPOLD_TOKEN=ваш_токен_леопольд ^
  -v %cd%/uploads:/app/uploads ^
  -v %cd%/prompts.json:/app/prompts.json ^
  -v %cd%/learning_examples.json:/app/learning_examples.json ^
  -v %cd%/templates_library.json:/app/templates_library.json ^
  testsites-app:latest
```

> Команда выше в формате Windows CMD.  
> Для PowerShell замените `%cd%` на `${PWD}`.

## 5) Что сохраняется между перезапусками

Через volume-монты сохраняются:

- `uploads/` — загруженные файлы и debug-логи
- `prompts.json` — сохраненные промты
- `learning_examples.json` — база примеров few-shot
- `templates_library.json` — библиотека пользовательских шаблонов

## 6) Частые проблемы

- **Порт 5000 занят**
  - Измените проброс в `docker-compose.yml`, например на `5001:5000`.
- **Контейнер падает с ошибкой токена**
  - Проверьте, что задан `LEOPOLD_TOKEN` в `.env`.
- **Healthcheck показывает `unhealthy`**
  - Проверьте логи:
    ```bash
    docker compose logs -f
    ```
  - Убедитесь, что приложение отвечает на `GET /health`.
- **Изменения кода не применяются**
  - Пересоберите образ:
    ```bash
    docker compose up --build -d
    ```

