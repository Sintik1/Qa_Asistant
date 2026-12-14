# QA TEST PLAN

## Цель
Обеспечить предсказуемое качество платформы на каждом этапе перехода от `TestSites` к `AI_Tester`.

## Область покрытия
- Генерация тест-кейсов из требований.
- Парсинг и формирование итогового CSV.
- Preview/confirm/reject flow.
- Learning loop (examples/anti-examples/feedback).
- Новые модули исполнения автотестов (по мере внедрения).

---

## 1. Стратегия тестирования

### 1.1 Unit
Покрываем "чистую" логику:
- CSV parser (`parse_ai_response_to_test_cases`).
- Табличная логика (`build_table_driven_test_cases`, `remove_ai_table_row_cases`).
- Prompt engine selectors/ranking.
- Валидация payload и нормализация полей.

### 1.2 Integration
Проверяем связки:
- Flask API + storage.
- Flask API + Leopold mock.
- Pending flow (`/process -> /confirm-result -> /download-result`).

### 1.3 E2E
Проверяем пользовательские сценарии в UI:
- загрузка файла(ов), генерация, предпросмотр;
- подтверждение OK + скачивание;
- отклонение Not OK + отсутствие скачивания.

### 1.4 Non-functional
- Производительность (большой документ).
- Надежность (повторные запросы, retries).
- Безопасность (token handling, no secret leakage in logs).

---

## 2. Тестовые наборы (обязательные)

## 2.1 Functional smoke (каждый коммит)
- `GET /health` -> 200.
- `POST /process` на простом документе -> `success=true`, есть `token`.
- `POST /confirm-result/<token>` -> пример сохранен.
- `GET /download-result/<token>` -> валидный CSV.
- `POST /reject-result/<token>` -> anti-example сохранен.

## 2.2 CSV parser regression
Сценарии:
- Step содержит запятые.
- Кавычки внутри значений.
- Повтор заголовка в середине ответа.
- Частично сломанный CSV.
- Ответ с fenced-блоком ```csv.

Ожидание:
- Колонки не "плывут";
- данные не теряются;
- fallback только если реально нельзя распарсить.

## 2.3 Table handling regression
Сценарии:
- документ с несколькими таблицами;
- таблица без data rows;
- таблица + обычные текстовые кейсы.

Ожидание:
- табличные шаги строятся корректно;
- не-табличные кейсы не пропадают;
- итог содержит и таблицы, и обычные кейсы.

## 2.4 Learning loop regression
Сценарии:
- OK -> запись в `learning_examples.json`.
- Not OK -> запись в `anti_examples.json` + `feedback.json`.
- Комментарий/рейтинг сохраняются.

## 2.5 Error-path regression
Сценарии:
- 401 от Leopold.
- timeout/504.
- пустой ответ ИИ.
- битый doc/docx.

Ожидание:
- понятная ошибка API;
- run/debug артефакты доступны;
- приложение не падает.

---

## 3. Acceptance criteria (release gate)

Релиз считается готовым, если:
- 100% smoke pass;
- >= 95% parser regression pass;
- 0 критических дефектов (P1/P0);
- не ухудшены baseline-метрики времени обработки;
- preview и download показывают один и тот же итог.

---

## 4. Метрики качества
- Pass rate smoke/regression.
- Среднее время `/process`.
- Процент fallback-парсинга (должен снижаться).
- Количество flaky тестов.
- Доля релевантных дефектов из авто-репортов.

---

## 5. Тест-кейсы QA (чеклист вручную)

- `QA-01` Генерация на реальном docx с таблицами.
- `QA-02` Проверка, что итог содержит "обычные" кейсы и таблицы.
- `QA-03` Сравнение preview с downloaded CSV.
- `QA-04` Confirm OK сохраняет обучение.
- `QA-05` Reject Not OK не скачивает файл и сохраняет anti-example.
- `QA-06` Повторный запуск с теми же файлами после очистки input.
- `QA-07` Ошибка 401/504 показывает корректное сообщение.
- `QA-08` Большой документ не приводит к падению сервера.

---

## 6. Автоматизация и окружение
- Unit/integration: `pytest`.
- E2E UI: `playwright`.
- Отчеты: `pytest --maxfail=1 -q` + json/html output.
- CI: запуск smoke на каждый PR, расширенный regression nightly.

---

## 7. Артефакты для расследования дефектов
Для каждого run сохраняем:
- входной request payload;
- raw AI response;
- parsed test_cases snapshot;
- final CSV snapshot;
- error trace (если был).

Это позволяет QA быстро локализовать проблему: генерация, парсинг, пост-обработка или экспорт.
