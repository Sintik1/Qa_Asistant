# Полное регрессионное тестирование — QA Assistant (TestSites)

Версия документа: 2026-06-17  
Назначение: единый чеклист для ручного и полуавтоматического регресса **всего** реализованного функционала проекта.

### Шаблон оформления тест-кейса

Каждый кейс ниже содержит:
- **Предусловие** — что подготовить до старта;
- **Шаги** — нумерованные действия (UI, API или файлы);
- **Ожидаемый результат** — критерии PASS;
- **Автотест** — если покрыто pytest (опционально).

Базовый URL: `http://127.0.0.1:5000` (или порт из `.env` / Docker).

---

## 0) Область покрытия

### Что входит
| Модуль | Маршруты / UI | Файлы |
|--------|---------------|-------|
| Инфраструктура | `GET /health`, Docker | `app.py`, `Dockerfile` |
| Навигация | `/`, вкладки | `templates/partials/app_nav.html` |
| Auth (MVP) | `/login`, `/register`, `POST /api/register` | `templates/login.html`, `register.html` |
| Тест-кейсы | `/process-ui`, `POST /process`, confirm/reject/download | `templates/index.html`, `leopold_client.py` |
| Предоценка | `/requirements-assessment`, parse/analyze/confirm/reject/download | `requirements_assessment.html`, `leopold_assessment_client.py` |
| Библиотеки | prompts, templates CRUD | `data/prompts.json`, `templates_library.json` |
| Learning | confirm/reject, learning cycle, reports | `data/learning_*.json`, `core/prompt_builder.py` |
| Контексты | project contexts API | `data/project_contexts.json` |
| Парсинг документов | `POST /extract-text`, parse-document | `core/document_loader.py`, `doc_reader.py`, `doc_legacy_reader.py` |
| CSV engine | парсинг ответа ИИ | `core/parse_engine.py`, `csv_writer.py` |
| Таблицы | table-driven кейсы | `core/table_engine.py` |

### Что не входит (заглушки / будущее)
- Вкладка «Тестирование API» (disabled в навигации)
- Серверная авторизация / БД пользователей
- Реальный микросервис регистрации (`REGISTRATION_SERVICE_URL` — отдельный прогон)

### Матрица: маршрут → тест-кейсы

| Маршрут | ID кейсов |
|---------|-----------|
| `GET /` | NAV-01 |
| `GET /health` | INF-01, AUTO-01 |
| `GET /login` | AUTH-01..AUTH-12 |
| `GET /register` | AUTH-20..AUTH-28 |
| `POST /api/register` | AUTH-30..AUTH-33 |
| `GET /process-ui` | NAV-02, TC-01 |
| `POST /process` | TC-02..TC-26, CHK-01..CHK-06, ERR-05 |
| `POST /confirm-result/<token>` | TC-20, LRN-01, ERR-02 |
| `POST /reject-result/<token>` | TC-21, LRN-02, ERR-02 |
| `GET /download-result/<token>` | TC-22, ERR-03 |
| `GET /requirements-assessment` | NAV-03, RA-01 |
| `POST /requirements-assessment/parse-document` | RA-10..RA-16, DOC-01..DOC-06, DOC-15 |
| `POST /requirements-assessment/analyze` | RA-20..RA-27, LEO-02 |
| `POST /requirements-assessment/confirm/<token>` | RA-30, RA-32 |
| `POST /requirements-assessment/reject/<token>` | RA-31 |
| `GET /requirements-assessment/download/<token>` | RA-33..RA-36, ERR-04 |
| `GET/POST /get-prompts`, save/delete | LIB-01..LIB-06 |
| `GET/POST /get-templates`, save/delete | LIB-10..LIB-15 |
| `GET /learning-report`, `POST /run-learning-cycle` | LRN-10..LRN-11 |
| `GET /get-project-contexts`, `POST /save-project-context` | CTX-01..CTX-04 |
| `GET /get-anti-examples`, `GET /get-feedback` | LRN-20..LRN-21 |
| `POST /save-learning-example`, `GET /get-learning-examples` | LRN-30..LRN-31 |
| `POST /extract-text` | DOC-10..DOC-15, ERR-01 |

---

## 0.1) Предусловия прогона

### Окружение
- [ ] Python 3.10+ установлен, `pip install -r requirements.txt` (в т.ч. `sharepoint-to-text` для `.doc`)
- [ ] В `.env` задан `LEOPOLD_TOKEN`
- [ ] (Опционально) `LEOPOLD_API_URL` — если URL отличается от дефолта
- [ ] Приложение запущено: `python run_app.py` (рекомендуется на Windows) или `python app.py` / Docker
- [ ] UI доступен: `http://127.0.0.1:5000` или `http://localhost:5000`
- [ ] LibreOffice **не требуется** для чтения `.doc`

### Тестовые артефакты (подготовить заранее)

| ID | Файл | Назначение |
|----|------|------------|
| DOC_MIXED | `.docx` с текстом + таблицей | Тест-кейсы, табличная логика |
| DOC_TEXT | `.docx` только текст | Нетабличные кейсы |
| DOC_OLD | `.doc` (Word 97–2003) | Предоценка и тест-кейсы; pure-Python (`sharepoint-to-text`) |
| PDF_SAMPLE | `.pdf` с текстом | Предоценка |
| MD_SAMPLE | `.md` | Предоценка |
| TXT_SAMPLE | `.txt` UTF-8 | Предоценка |
| TXT_CP1251 | `.txt` Windows-1251 | Кодировка plain text |

### Фиксация прогона
- Дата, версия/снимок проекта, ОС, браузер
- Использованные тестовые файлы
- Результат: PASS / FAIL / SKIP / BLOCKED по каждому блоку

---

## 1) Инфраструктура (INF)

### INF-01: Healthcheck
**Приоритет:** Critical | **Тип:** API

**Шаги:**
1. Выполнить запрос:
```bash
curl -s http://127.0.0.1:5000/health
```
2. Проверить HTTP-код и тело ответа.

**Ожидаемый результат:**
- HTTP 200
- Обязательные поля:
  - `status`: `"ok"`
  - `doc_reader`: объект диагностики `.doc`
    - `available`: `true` / `false` (установлен ли `sharepoint-to-text`)
    - `package`: `"sharepoint-to-text"`
    - `import_name`: `"sharepoint2text"`
- Если `doc_reader.available` = `false` — дополнительно массив `warnings` с подсказкой установить пакет

**Пример (пакет установлен):**
```json
{
  "status": "ok",
  "doc_reader": {
    "available": true,
    "import_name": "sharepoint2text",
    "package": "sharepoint-to-text"
  }
}
```

**Автотест:** `tests/test_api_smoke.py::test_health_smoke` (проверяет `status=ok`; поле `doc_reader` — см. INF-01b)

---

### INF-01b: Healthcheck — статус doc_reader
**Приоритет:** Medium | **Тип:** API

**Предусловие:** выполнен INF-01.

**Шаги:**
1. Разобрать JSON ответа `GET /health`.
2. Проверить блок `doc_reader`.

**Ожидаемый результат:**
- `doc_reader.available` = `true`, если выполнен `pip install -r requirements.txt` (как у вас сейчас);
- `doc_reader.available` = `false` + `warnings[]`, если пакет не установлен (при этом `.docx` всё равно работает).

**Автотест:** `tests/test_api_smoke.py::test_health_smoke`

---

### INF-02: Docker healthcheck (если используется Docker)
**Приоритет:** High | **Тип:** Ops

**Шаги:**
1. `docker compose up --build -d`
2. `docker compose ps` — статус healthy
3. Открыть `http://localhost:5000/health`

**Ожидаемый результат:** контейнер healthy, endpoint отвечает 200.

---

### INF-03: Загрузка конфигурации Leopold
**Приоритет:** High | **Тип:** Config

**Шаги:**
1. Проверить `integrations/leopold_config.py`
2. Убедиться, что `LEOPOLD_TOKEN` читается из `.env`
3. Убедиться, что оба клиента используют `LEOPOLD_API_URL`

**Ожидаемый результат:** при отсутствии токена analyze/process возвращают ошибку конфигурации, а не 500 без сообщения.

---

## 2) Навигация (NAV)

### NAV-01: Корень редиректит на login
**Приоритет:** Medium | **Тип:** UI

**Шаги:**
1. Открыть в браузере `http://127.0.0.1:5000/`.
2. Дождаться загрузки страницы.

**Ожидаемый результат:** URL изменился на `/login`; отображается форма входа.

---

### NAV-02: Вкладка «Написание тест-кейсов»
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. Войти → `/process-ui`
2. Проверить активную вкладку `app.nav.testCases`
3. Проверить заголовок «Написание тест-кейсов»

**Ожидаемый результат:** страница формы генерации, вкладка активна.

---

### NAV-03: Вкладка «Предоценка требований»
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. Нажать `app.nav.requirementsAssessment`
2. URL = `/requirements-assessment`

**Ожидаемый результат:** форма предоценки, вкладка активна.

---

### NAV-04: Вкладка «Тестирование API» — заглушка
**Приоритет:** Low | **Тип:** UI

**Шаги:**
1. Войти и открыть `/process-ui`.
2. Найти вкладку `app.nav.apiTesting` в навигации.
3. Попытаться кликнуть по ней.

**Ожидаемый результат:** элемент disabled (или не кликабелен); URL не меняется.

---

### NAV-05: Переключение вкладок сохраняет черновик предоценки
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. На предоценке загрузить документ → текст в textarea
2. Перейти на «Написание тест-кейсов»
3. Вернуться на «Предоценка требований»

**Ожидаемый результат:**
- Текст документа сохранён (`sessionStorage`)
- Подсказка «Загруженный документ: …» (если был файл)
- Анализ ещё не запускался — данные на месте

---

## 3) Регистрация и вход (AUTH)

> Детальные шаги B-M10..B-M19 см. также `docs/MANUAL_REGRESSION_B.md`

### AUTH-01: Страница `/login` доступна
**Приоритет:** Critical | **Тип:** UI

**Предусловие:** приложение запущено.

**Шаги:**
1. Открыть в браузере `GET /login` (`http://127.0.0.1:5000/login`).
2. Убедиться, что страница загрузилась без ошибок в консоли.
3. Проверить наличие элементов по `data-test-id`: `login.container`, `login.input.email`, `login.input.password`, `login.submit`, `login.link.register`.

**Ожидаемый результат:** форма входа отображается; поля Email и Пароль доступны; ссылка «Зарегистрироваться» ведёт на `/register`.

---

### AUTH-02: Пустые поля входа
**Приоритет:** Critical | **Тип:** UI

**Предусловие:** открыта `/login`.

**Шаги:**
1. Оставить поля Email и Пароль пустыми.
2. Нажать «Войти» (`login.submit`).

**Ожидаемый результат:** под полями появляются сообщения об ошибках (`login.error.email`, `login.error.password`); запрос на сервер не отправляется; URL остаётся `/login`.

---

### AUTH-03: Невалидный email на входе
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. На `/login` ввести в Email: `not-an-email`.
2. Ввести валидный по правилам пароль (например `Test123!`).
3. Нажать «Войти».

**Ожидаемый результат:** ошибка валидации email под полем; вход не выполнен.

---

### AUTH-04: Валидация пароля на входе (8+, регистр, цифра, спецсимвол)
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. На `/login` ввести валидный email зарегистрированного пользователя.
2. По очереди проверить пароли: `short` (меньше 8), `nouppercase1!`, `NOLOWERCASE1!`, `NoDigits!!`, `NoSpecial1` — после каждого нажать «Войти».

**Ожидаемый результат:** для каждого невалидного пароля — сообщение под полем пароля; запрос не уходит до исправления.

---

### AUTH-05: Неверный логин/пароль — счётчик попыток
**Приоритет:** Critical | **Тип:** UI

**Предусловие:** в `localStorage` есть пользователь `user@test.com` / `Test123!`; в DevTools → Application очистить ключи попыток входа (если есть).

**Шаги:**
1. На `/login` ввести `user@test.com` и неверный пароль.
2. Нажать «Войти» — зафиксировать счётчик попыток (`login.attempts`).
3. Повторить шаги 1–2 ещё 4 раза (всего 5 неверных попыток).

**Ожидаемый результат:** после 1-й ошибки счётчик показывает «5» (или аналог); с каждой ошибкой уменьшается; после исчерпания попыток появляется блок CAPTCHA (`login.captcha.row`), кнопка входа заблокирована без CAPTCHA.

---

### AUTH-06: CAPTCHA восстанавливает попытки
**Приоритет:** Critical | **Тип:** UI

**Предусловие:** выполнен AUTH-05 — CAPTCHA видна, попытки = 0.

**Шаги:**
1. Установить галочку «Я не робот» (`login.input.captchaCheck`).
2. Ввести корректные email и пароль.
3. Нажать «Войти».

**Ожидаемый результат:** счётчик попыток восстановлен (5); при успешном пароле — редирект на `/process-ui`.

---

### AUTH-07: Успешный вход → `/process-ui`
**Приоритет:** Critical | **Тип:** UI

**Предусловие:** пользователь зарегистрирован (AUTH-25) или есть в `localStorage.users`.

**Шаги:**
1. Открыть `/login`.
2. Ввести валидный email и пароль.
3. Нажать «Войти».

**Ожидаемый результат:** редирект на `/process-ui`; активна вкладка «Написание тест-кейсов»; в `localStorage` записан текущий пользователь.

---

### AUTH-08: «Забыли пароль?» — заглушка MVP
**Приоритет:** Low | **Тип:** UI

**Шаги:**
1. На `/login` нажать ссылку «Забыли пароль?» (`login.link.forgotPassword`).

**Ожидаемый результат:** показывается MVP-заглушка (alert или сообщение), что восстановление не реализовано; страница не ломается.

---

### AUTH-20: Страница `/register` — поля и layout
**Приоритет:** Critical | **Тип:** UI

**Шаги:**
1. Открыть `GET /register`.
2. Проверить поля: email, пароль, подтверждение пароля, имя, фамилия, CAPTCHA, кнопка регистрации.
3. Проверить локаторы `register.*` в DOM.

**Ожидаемый результат:** все поля отображаются; ссылка на вход ведёт на `/login`.

---

### AUTH-21: Email — пустой / неверный формат
**Приоритет:** Critical | **Тип:** UI

**Шаги:**
1. На `/register` оставить Email пустым → нажать «Зарегистрироваться».
2. Ввести `bad-email` → отправить форму.

**Ожидаемый результат:** ошибка «обязательное поле» / «неверный формат email»; запись в `users` не создаётся.

---

### AUTH-22: Пароль — все правила валидации
**Приоритет:** Critical | **Тип:** UI

**Шаги:**
1. Заполнить email `newuser@test.com`.
2. По очереди ввести невалидные пароли (как в AUTH-04) и отправить форму.

**Ожидаемый результат:** для каждого нарушения правила — сообщение под полем пароля; регистрация не завершается.

---

### AUTH-23: Подтверждение пароля — пустое / не совпадает
**Приоритет:** Critical | **Тип:** UI

**Шаги:**
1. Заполнить email и валидный пароль `Test123!`.
2. Оставить «Подтверждение пароля» пустым → отправить.
3. Ввести другой пароль в подтверждение → отправить.

**Ожидаемый результат:** ошибки «подтвердите пароль» / «пароли не совпадают».

---

### AUTH-24: CAPTCHA обязательна
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. Заполнить все поля валидными данными, **не** отмечая CAPTCHA (`register.input.captchaCheck`).
2. Нажать «Зарегистрироваться».

**Ожидаемый результат:** ошибка CAPTCHA; пользователь не создан.

---

### AUTH-25: Успешная регистрация
**Приоритет:** Critical | **Тип:** UI + localStorage

**Шаги:**
1. На `/register` ввести уникальный email, пароль `Test123!`, подтверждение, имя/фамилию.
2. Отметить CAPTCHA.
3. Нажать «Зарегистрироваться».

**Ожидаемый результат:** в `localStorage.users` новая запись; редирект на `/login`; сообщение об успехе (если есть).

---

### AUTH-26: Уникальность email (case-insensitive)
**Приоритет:** Critical | **Тип:** UI

**Предусловие:** пользователь `dup@test.com` уже зарегистрирован.

**Шаги:**
1. На `/register` ввести `Dup@Test.COM` (другой регистр) с валидным паролем и CAPTCHA.
2. Отправить форму.

**Ожидаемый результат:** ошибка «email уже занят»; дубликат в `users` не создаётся.

---

### AUTH-27: Имя/фамилия — мягкая валидация
**Приоритет:** Medium | **Тип:** UI

**Шаги:**
1. Зарегистрировать пользователя с пустыми именем/фамилией (если поля необязательны).
2. Зарегистрировать с именем из одного символа и с очень длинной строкой (если есть лимит).

**Ожидаемый результат:** мягкая валидация — либо принимается, либо понятное предупреждение без падения страницы.

---

### AUTH-30: `POST /api/register` — мок-успех (без REGISTRATION_SERVICE_URL)
**Приоритет:** High | **Тип:** API

**Предусловие:** `REGISTRATION_SERVICE_URL` **не** задан.

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/api/register ^
  -H "Content-Type: application/json" ^
  -d "{"email":"api@test.com","password":"Test123!"}"
```

**Ожидаемый результат:** HTTP 200; JSON: `success=true`, поля `user`, `run_id`.

---

### AUTH-31: `POST /api/register` — нет email
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/api/register ^
  -H "Content-Type: application/json" ^
  -d "{"password":"Test123!"}"
```

**Ожидаемый результат:** HTTP 400; `error_code=VALIDATION_ERROR`.

---

### AUTH-32: `POST /api/register` — нет password
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/api/register ^
  -H "Content-Type: application/json" ^
  -d "{"email":"api2@test.com"}"
```

**Ожидаемый результат:** HTTP 400; `error_code=VALIDATION_ERROR`.

---

### AUTH-33: `POST /api/register` — прокси (с REGISTRATION_SERVICE_URL)
**Приоритет:** Medium | **Тип:** API

**Предусловие:** в `.env` задан `REGISTRATION_SERVICE_URL` на тестовый mock/staging.

**Шаги:**
1. Отправить `POST /api/register` с валидным телом.
2. Проверить логи/ответ внешнего сервиса.

**Ожидаемый результат:** запрос проксируется; тело ответа соответствует внешнему сервису (не локальный mock).

---

## 4) Написание тест-кейсов (TC)

### TC-01: UI форма — все поля присутствуют
**Приоритет:** High | **Тип:** UI

**Предусловие:** выполнен вход (AUTH-07).

**Шаги:**
1. Открыть `/process-ui`.
2. Проверить наличие: загрузка requirements (`process.input.requirementsFile`), templates (`process.input.templatesFile`), textarea промта (`process.input.prompt`), выбор проекта (`process.select.projectId`), поле «Название задачи», кнопка отправки (`process.submit`).

**Ожидаемый результат:** все элементы формы видимы и доступны.

---

### TC-02: Happy path — только промт (без файлов)
**Приоритет:** Critical | **Тип:** E2E

**Предусловие:** валидный `LEOPOLD_TOKEN`; вход выполнен.

**Шаги:**
1. Открыть `/process-ui`.
2. Ввести промт (например: «Сгенерируй 3 регрессионных тест-кейса, формат CSV»).
3. **Не** загружать файл требований.
4. Нажать «Отправить» / `process.submit`.
5. Дождаться модалки preview.

**Ожидаемый результат:** `success=true`, `token`, `run_id`, `preview_test_cases[]` не пуст.

**Автотест (mock):** `test_api_smoke.py::test_process_and_download_smoke`

---

### TC-03: Happy path — DOC_MIXED (текст + таблица)
**Приоритет:** Critical | **Тип:** E2E

**Предусловие:** `LEOPOLD_TOKEN` задан; файл **DOC_MIXED** подготовлен.

**Шаги:**
1. На `/process-ui` ввести промт для генерации регрессионных тест-кейсов.
2. Загрузить **DOC_MIXED**.
3. Нажать «Отправить» / запустить генерацию.
4. Дождаться модалки preview.

**Ожидаемый результат:** `success=true`, есть `token`, `run_id`, `preview_test_cases[]`; в preview есть и табличные, и нетабличные кейсы.

---

### TC-04: Happy path — DOC_TEXT (без таблиц)
**Приоритет:** High | **Тип:** E2E

**Предусловие:** файл **DOC_TEXT** (без таблиц).

**Шаги:**
1. Повторить TC-03 с **DOC_TEXT** вместо DOC_MIXED.
2. Открыть `uploads/debug/<run_id>/processed.csv`.

**Ожидаемый результат:** генерация успешна; кейсы нетабличные; нет артефактов table-driven без таблиц в ТЗ.

---

### TC-05: Загрузка templates_file
**Приоритет:** Medium | **Тип:** E2E

**Шаги:**
1. На `/process-ui` загрузить requirements + файл **templates_file** (.docx).
2. Запустить `/process`.

**Ожидаемый результат:** в `uploads/debug/<run_id>/request.json` указан templates; генерация завершается без ошибки.

---

### TC-06: Выбор project_id
**Приоритет:** Medium | **Тип:** UI/API

**Шаги:**
1. На `/process-ui` выбрать `project_id` из списка (или ввести новый, если поддерживается).
2. Запустить генерацию с минимальным промтом.
3. Открыть `request.json` в debug-папке.

**Ожидаемый результат:** выбранный `project_id` попал в запрос к Leopold.

---

### TC-07: Debug-артефакты per-run
**Приоритет:** Critical | **Тип:** Files

**Предусловие:** выполнен TC-03; известен `run_id`.

**Шаги:**
1. Открыть каталог `uploads/debug/<run_id>/` в проводнике или IDE.
2. Проверить наличие файлов: `raw_ai.txt`, `request.json`, `response.json`, `processed.csv`.
3. Открыть каждый файл и убедиться, что не пустой.
4. Сверить `request.json` с введённым в UI промтом и project_id.

**Ожидаемый результат:** все 4 файла существуют и не пустые; request соответствует вводу пользователя.

---

### TC-08: Логи Leopold (тест-кейсы)
**Приоритет:** High | **Тип:** Files

**Шаги:**
1. После успешного TC-03 открыть `uploads/leopold_api_request.json` и `uploads/leopold_api_response.json` (или копии в debug).
2. Проверить `system_prompt` в request.

**Ожидаемый результат:** system_prompt ориентирован на CSV-тест-кейсы; `DEBUG_PREFIX=leopold_api` в именах логов.

---

### TC-09: Многострочные Step в CSV
**Приоритет:** Critical | **Тип:** Data

**Шаги:**
1. Открыть `uploads/debug/<run_id>/processed.csv` после TC-03.
2. Найти кейс с несколькими шагами.
3. Проверить структуру строк.

**Ожидаемый результат:** первая строка кейса — заполнены `Name` и `Status`; продолжения шагов — пустые `Name`/`Status`, отдельные значения в `Step`.

---

### TC-10: Preview == Download
**Приоритет:** Critical | **Тип:** Data

**Шаги:**
1. В UI открыть preview результата.
2. Сохранить содержимое preview (или экспорт).
3. Нажать «ОК», скачать CSV (`GET /download-result/<token>`).
4. Сравнить файлы построчно (колонки `Name;Status;Step;Expected Result`).

**Ожидаемый результат:** preview и скачанный CSV идентичны по содержанию и структуре.

---

### TC-11: Модалка предпросмотра — локаторы
**Приоритет:** Medium | **Тип:** UI

**Шаги:**
1. После генерации открыть модалку preview.
2. Проверить локаторы: `process.preview.*`, кнопки `process.preview.confirm`, `process.preview.reject`.

**Ожидаемый результат:** таблица кейсов отображается; кнопки «ОК» и «Не так» активны.

---

### TC-12: ОК — confirm + скачивание
**Приоритет:** Critical | **Тип:** E2E

**Предусловие:** выполнен TC-03, открыта модалка preview.

**Шаги:**
1. (Опционально) выбрать оценку и комментарий.
2. Нажать «ОК» (`process.preview.confirm`).
3. Дождаться автоматического скачивания CSV или нажать ссылку download.
4. Проверить `data/learning_examples.json`.

**Ожидаемый результат:** CSV скачан; pending подтверждён; learning example сохранён.

**Автотест (mock):** `test_confirm_and_reject_smoke` (confirm часть)

---

### TC-13: Не так — reject
**Приоритет:** Critical | **Тип:** E2E

**Предусловие:** preview после `/process`, token известен.

**Шаги:**
1. Нажать «Не так» (`process.preview.reject`).
2. (Опционально) указать причину в комментарии.
3. Проверить отсутствие `uploads/pending/<token>.json`.
4. Проверить `data/anti_examples.json`.

**Ожидаемый результат:** pending удалён; anti-example и feedback сохранены.

**Автотест (mock):** `test_confirm_and_reject_smoke` (reject часть)

---

### TC-14: Закрытие модалки = reject
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. Получить preview после `/process` (не подтверждать).
2. Закрыть модалку крестиком / кликом вне окна.
3. Проверить `uploads/pending/<token>.json`.

**Ожидаемый результат:** поведение как reject — pending удалён или помечен отклонённым; повторный download по token недоступен.

---

### TC-15: Оценка и комментарий в preview
**Приоритет:** Medium | **Тип:** UI

**Шаги:**
1. В модалке preview выбрать оценку (`process.preview.feedback.select.rating`).
2. Ввести комментарий (`process.preview.feedback.input.comment`).
3. Нажать «ОК».

**Ожидаемый результат:** оценка и комментарий сохранены в `data/feedback.json` (или аналог).

---

### TC-20: `POST /confirm-result/<token>` — повторный confirm
**Приоритет:** Medium | **Тип:** API

**Шаги:**
1. Выполнить TC-12 — получить `token`.
2. Повторно: `POST /confirm-result/<token>` с тем же телом.

**Ожидаемый результат:** HTTP 200, `success=true` (идемпотентность); файл CSV доступен.

---

### TC-21: `POST /reject-result/<token>` — несуществующий token
**Приоритет:** Medium | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/reject-result/nonexistent-token-12345
```

**Ожидаемый результат:** HTTP 200, `success=true` (без 500).

---

### TC-22: `GET /download-result/<fake>` — 404
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -o NUL -w "%%{http_code}" http://127.0.0.1:5000/download-result/fake-token-xyz
```

**Ожидаемый результат:** HTTP 404, `error_code=RESULT_NOT_FOUND`.

**Автотест:** `test_api_error_contract.py`

---

### TC-23: Очистка uploads после process
**Приоритет:** Medium | **Тип:** Files

**Шаги:**
1. Зафиксировать список файлов в `uploads/` до `/process`.
2. Загрузить requirements через UI и выполнить process.
3. Снова просмотреть `uploads/` (кроме `pending/`, `debug/`).

**Ожидаемый результат:** временный загруженный `.docx` удалён; остаются только pending/debug артефакты.

---

### TC-24: Плейсхолдеры в промте
**Приоритет:** Medium | **Тип:** Integration

**Шаги:**
1. На `/process-ui` ввести промт с маркером `*Тут текст требований*` (или аналог из UI).
2. Загрузить файл **DOC_TEXT** в поле requirements.
3. Запустить `/process`.
4. Открыть `uploads/debug/<run_id>/request.json` → поле с итоговым промтом для Leopold.

**Ожидаемый результат:** маркер заменён извлечённым текстом из файла; в API уходит полный промт.

---

### TC-25: Smart prompt engine (quality score в ответе)
**Приоритет:** Medium | **Тип:** API

**Шаги:**
1. `POST /process` с коротким/неполным промтом.
2. Разобрать JSON-ответ.

**Ожидаемый результат:** поля `quality_score`, `quality_issues`, `recommendations` присутствуют (smart prompt engine).

---


## 4.1) Chunking (CHK)

> Предусловие: `CHUNKING_ENABLED=1` в `.env`, перезапуск приложения.

### CHK-01: Малое ТЗ → single mode
**Приоритет:** High | **Тип:** E2E | **FR:** FR-TC-13

**Предусловие:** `CHUNKING_ENABLED=1`; файл **DOC_TEXT** небольшого размера (< `CHUNK_SINGLE_MAX`).

**Шаги:**
1. `POST /process` с DOC_TEXT.
2. В ответе проверить `processing.mode` и `chunks_total`.

**Ожидаемый результат:** `processing.mode=single`, `chunks_total=1`.

---

### CHK-02: Большое ТЗ → chunked mode
**Приоритет:** Critical | **Тип:** E2E | **FR:** FR-TC-13

**Предусловие:** большой файл требований или уменьшить `CHUNK_SINGLE_MAX` в `.env`.

**Шаги:**
1. Запустить `/process` с большим ТЗ.
2. Проверить JSON-ответ и `uploads/debug/<run_id>/chunk_plan.json`.

**Ожидаемый результат:** `processing.mode=chunked`, `chunks_total>1`; план чанков сохранён.

---

### CHK-03: chunks_ok / chunks_failed при сбое чанка
**Приоритет:** High | **Тип:** Integration | **FR:** FR-TC-14

**Шаги:**
1. Симулировать сбой одного чанка (staging / `test_chunk_processor`).
2. Завершить process.

**Ожидаемый результат:** в ответе `chunks_ok` и `chunks_failed`; остальные чанки обработаны; warning в логах.

---

### CHK-04: CHUNKING_ENABLED=0
**Приоритет:** Medium | **Тип:** Config

**Шаги:**
1. Установить `CHUNKING_ENABLED=0`, перезапустить приложение.
2. Запустить process с большим ТЗ.

**Ожидаемый результат:** один запрос без `chunk_plan.json`.

---

### CHK-05: Table-driven при chunked + таблицы
**Приоритет:** High | **Тип:** E2E | **FR:** FR-TC-11

**Предусловие:** CHK-02 + **DOC_MIXED**.

**Шаги:**
1. Chunked process с DOC_MIXED.
2. Проверить CSV на table-driven кейсы.

**Ожидаемый результат:** табличные кейсы присутствуют после merge.

---

### CHK-06: chunk_plan.json в debug
**Приоритет:** Medium | **Тип:** Files | **FR:** FR-TC-16

**Шаги:**
1. После CHK-02 открыть `uploads/debug/<run_id>/chunk_plan.json`.

**Ожидаемый результат:** файл существует, JSON валиден.

---

## 4.2) Имена файлов и Name в CSV (HLD)

### HLD-TC-01: Имя CSV по полю «Название задачи»
**Приоритет:** High | **Тип:** E2E | **FR:** FR-TC-05, FR-TC-10

**Шаги:**
1. На `/process-ui` в поле «Название задачи» ввести `CRM-123`.
2. Генерация → preview → «ОК» → скачать CSV.

**Ожидаемый результат:** имя файла `Тест кейсы.CRM-123.csv`.

**Автотест:** `tests/test_download_names.py`

---

### HLD-TC-02: Имя CSV по имени файла ТЗ
**Приоритет:** High | **Тип:** E2E | **FR:** FR-TC-05

**Шаги:**
1. Оставить «Название задачи» пустым.
2. Загрузить `ТЗ.docx` → confirm → download.

**Ожидаемый результат:** `Тест кейсы.ТЗ.csv`.

---

### HLD-TC-03: Короткий Name без [Раздел N]
**Приоритет:** High | **Тип:** Data | **FR:** FR-TC-15

**Шаги:**
1. TC-03 с DOC_MIXED при `CHUNKING_ENABLED=1`.
2. Проверить колонку `Name` в CSV.

**Ожидаемый результат:** без `[Раздел N]`; без абзацев >100 симв.

**Автотест:** `test_chunk_merge.py`, `test_text_sections.py`

---

### HLD-RA-01: Имя файла предоценки
**Приоритет:** High | **Тип:** E2E | **FR:** FR-RA-07, FR-RA-08

**Шаги:**
1. Указать «Название задачи» = `Release-1`.
2. RA-20 → confirm → скачать DOCX.

**Ожидаемый результат:** `Предоценка и анализ требований.Release-1.docx`.

**Автотест:** `tests/test_download_names.py`

---


## 5) Предоценка требований (RA)

### RA-01: UI — все элементы формы
**Приоритет:** High | **Тип:** UI

**Предусловие:** вход выполнен.

**Шаги:**
1. Открыть `/requirements-assessment`.
2. Проверить элементы: `requirements.input.file`, `requirements.input.documentText`, `requirements.select.language`, `requirements.btn.parse`, `requirements.btn.analyze`, `requirements.btn.clear`, поле «Название задачи».

**Ожидаемый результат:** форма предоценки полностью отображается.

---

### RA-10: Парсинг DOCX через UI
**Приоритет:** Critical | **Тип:** E2E

**Шаги:**
1. Открыть `/requirements-assessment`.
2. Выбрать файл **DOC_MIXED** (`requirements.input.file`).
3. Нажать «Извлечь текст» (`requirements.btn.parse`).
4. Дождаться статуса success и заполнения textarea.

**Ожидаемый результат:** `char_count` > 0; текст содержит фрагменты из документа; подсказка «Загруженный документ: …».

---

### RA-11: Парсинг PDF
**Приоритет:** High | **Тип:** API/UI

**Шаги:**
1. На предоценке выбрать **PDF_SAMPLE**.
2. Нажать «Извлечь текст» / `requirements.btn.parse`.
3. Или: `curl -F "file=@PDF_SAMPLE.pdf" http://127.0.0.1:5000/requirements-assessment/parse-document`

**Ожидаемый результат:** `success=true`, `char_count>0`, текст в textarea.

---

### RA-12: Парсинг Markdown
**Приоритет:** High | **Тип:** API/UI

**Шаги:** повторить RA-11 с **MD_SAMPLE.md**.

**Ожидаемый результат:** текст извлечён, markdown-разметка сохранена или нормализована читаемо.

---

### RA-13: Парсинг TXT (UTF-8)
**Приоритет:** High | **Тип:** API/UI

**Шаги:** повторить RA-11 с **TXT_SAMPLE** (UTF-8).

**Ожидаемый результат:** кириллица читаема, `char_count>0`.

---

### RA-14: Парсинг DOC (legacy .doc)
**Приоритет:** High | **Тип:** API/UI

**Предусловие:** `pip install sharepoint-to-text`; файл **DOC_OLD** подготовлен.

**Шаги:**
1. На предоценке выбрать **DOC_OLD**.
2. Нажать «Извлечь текст».
3. Прочитать первые 500 символов в textarea.

**Ожидаемый результат:**
- success, `char_count` > 0;
- **нет** сообщения про LibreOffice / `soffice`;
- кириллица читаемая (без «кракозябр»).

**Автотест:** ручной (нужен DOC_OLD); см. также DOC-15.

---

### RA-15: Неподдерживаемый формат (например .xlsx)
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/requirements-assessment/parse-document ^
  -F "file=@sample.xlsx"
```

**Ожидаемый результат:** HTTP 400, `error_code=UNSUPPORTED_FORMAT`.

---

### RA-16: Пустой документ после парсинга
**Приоритет:** High | **Тип:** API

**Шаги:** загрузить пустой `.txt` или `.docx` без содержимого → parse.

**Ожидаемый результат:** HTTP 400, `error_code=EMPTY_DOCUMENT`.

---

### RA-17: Ручное редактирование textarea перед анализом
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. Извлечь текст из DOC_MIXED.
2. Вручную дописать/изменить текст в textarea.
3. Запустить анализ.
4. Открыть `uploads/leopold_api_assessment_request.json`.

**Ожидаемый результат:** в request уходит отредактированный текст из textarea, не оригинал файла.

---

### RA-18: Кнопка «Очистить»
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. Загрузить документ, извлечь текст.
2. Нажать «Очистить» (`requirements.btn.clear`).
3. Проверить DevTools → Application → sessionStorage.

**Ожидаемый результат:** textarea пуст; file input сброшен; ключи черновика предоценки удалены из sessionStorage.

---

### RA-19: Черновик не очищается при смене вкладки (до анализа)
**Приоритет:** High | **Тип:** UI

**Шаги:** см. NAV-05 — загрузить документ на предоценке, переключить вкладку туда-обратно **до** анализа.

**Ожидаемый результат:** текст и имя файла сохранены.

---

### RA-20: Анализ — happy path
**Приоритет:** Critical | **Тип:** E2E

**Предусловие:** `LEOPOLD_TOKEN`; в textarea непустой текст (после RA-10 или вручную).

**Шаги:**
1. (Опционально) выбрать язык анализа.
2. Нажать «Запустить анализ» (`requirements.btn.analyze`).
3. Дождаться модалки preview.
4. Записать `token` и `run_id` из ответа (Network → analyze).

**Ожидаемый результат:**
- модалка preview открыта;
- `token`, `run_id` в JSON;
- структура `analysis`: summary, issues, classification, time_estimate.

---

### RA-26: Оценка времени в preview (не fallback)
**Приоритет:** Critical | **Тип:** E2E / Integration

**Предусловие:** `LEOPOLD_TOKEN`; успешный ответ Leopold с оценкой (JSON `testing_estimation` или текст «Начальная оценка» / «Итоговая оценка»).

**Шаги:**
1. Загрузить DOC_MIXED на предоценке, извлечь текст.
2. Запустить анализ (RA-20).
3. В модалке preview открыть блок «Оценка времени».
4. В DevTools / JSON preview проверить `time_estimate.is_fallback`.

**Ожидаемый результат:**
- в preview таблица времени с цифрами из ответа нейросети;
- **нет** строки «Оценка по умолчанию (нейросеть не указала детализацию)»;
- `time_estimate.is_fallback` ≠ true.

**Автотест:** `test_alternative_time_labels_from_markdown`, `test_full_response_has_all_sections_in_report` в `test_assessment_report.py`

---

### RA-27: Confirm/download — время совпадает с preview
**Приоритет:** High | **Тип:** E2E

**Предусловие:** RA-20 и RA-26 — в preview есть оценка времени.

**Шаги:**
1. Зафиксировать в preview значения `base_days`, запас, итого.
2. Подтвердить анализ (RA-30).
3. Скачать TXT или DOCX.
4. Найти в файле блок оценки времени.

**Ожидаемый результат:** те же цифры, что в preview; разделы issues и classification на месте.

---

### RA-21: Анализ — пустой document_text
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/requirements-assessment/analyze ^
  -H "Content-Type: application/json" ^
  -d "{"document_text":""}"
```

**Ожидаемый результат:** HTTP 400, `error_code=VALIDATION_ERROR`.

---

### RA-22: Язык анализа — auto / ru / en
**Приоритет:** Medium | **Тип:** UI/API

**Шаги:**
1. Заполнить textarea текстом на русском.
2. По очереди выбрать язык `auto`, `ru`, `en` и запустить анализ.
3. Сравнить `leopold_api_assessment_request.json` (языковые инструкции в prompt).

**Ожидаемый результат:** язык влияет на формулировки в system/user prompt.

---

### RA-23: Логи Leopold (предоценка)
**Приоритет:** High | **Тип:** Files

**Шаги:**
1. После RA-20 открыть `uploads/leopold_api_assessment_request.json` и `leopold_api_assessment_response.json`.
2. Проверить `system_prompt` и `contents[0].text`.

**Ожидаемый результат:** system_prompt на русском; в text — полный документ для анализа.

---

### RA-24: Промпт не смешивается с тест-кейсами
**Приоритет:** Critical | **Тип:** Integration

**Шаги:**
1. Выполнить TC-03 и RA-20 в одной сессии.
2. Сравнить `leopold_api_request.json` (тест-кейсы) и `leopold_api_assessment_request.json`.

**Ожидаемый результат:** разные `system_prompt`; промпты не смешаны.

---

### RA-25: Черновик очищается после успешного analyze
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. Загрузить документ, запустить анализ (RA-20).
2. После успешного analyze проверить textarea и sessionStorage.

**Ожидаемый результат:** форма сброшена — textarea пуст, черновик очищен.

---

### RA-30: Preview — подтверждение
**Приоритет:** Critical | **Тип:** E2E

**Шаги:**
1. RA-20 → в preview нажать «Подтвердить» (`requirements.preview.confirm`).
2. Проверить появление кнопок выгрузки JSON/DOCX/PDF.

**Ожидаемый результат:** панель выгрузки активна; pending сохранён до confirm.

---

### RA-31: Preview — отмена / закрытие
**Приоритет:** High | **Тип:** E2E

**Шаги:**
1. RA-20 → нажать «Отмена» или закрыть модалку.
2. Попробовать `GET /requirements-assessment/download/<token>`.

**Ожидаемый результат:** pending удалён; download 404 / `RESULT_NOT_FOUND`.

---

### RA-32: Ручная правка JSON в preview
**Приоритет:** High | **Тип:** UI

**Шаги:**
1. В preview отредактировать JSON в `requirements.preview.editInput` (изменить summary).
2. Confirm → download JSON.

**Ожидаемый результат:** в скачанном файле — отредактированное значение summary.

---

### RA-33: Выгрузка JSON
**Приоритет:** Critical | **Тип:** E2E

**Шаги:**
1. RA-30 → нажать «Скачать JSON».
2. Открыть файл в редакторе.

**Ожидаемый результат:** валидный JSON с `analysis` и `metadata`; структура issues/classification/time_estimate.

---

### RA-34: Выгрузка DOCX
**Приоритет:** High | **Тип:** E2E

**Шаги:**
1. После confirm нажать «Скачать DOCX».
2. Открыть документ в Word/LibreOffice.

**Ожидаемый результат:** читаемый отчёт; разделы summary, issues, оценка времени на месте.

---

### RA-35: Выгрузка PDF
**Приоритет:** High | **Тип:** E2E

**Шаги:**
1. После confirm нажать «Скачать PDF».
2. Открыть PDF.

**Ожидаемый результат:** PDF открывается; текст не обрезан критично.

---

### RA-36: Download без confirm / fake token
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -o NUL -w "%%{http_code}" http://127.0.0.1:5000/requirements-assessment/download/fake-token-xyz
```

**Ожидаемый результат:** HTTP 404, `error_code=RESULT_NOT_FOUND`.

---

## 6) Библиотеки промтов и шаблонов (LIB)

### LIB-01: `GET /get-prompts` — список
**Приоритет:** Medium | **Тип:** API

**Шаги:**
```bash
curl -s http://127.0.0.1:5000/get-prompts
```

**Ожидаемый результат:** HTTP 200, JSON-массив промтов из `data/prompts.json`.

---

### LIB-02: `POST /save-prompt` — создать
**Приоритет:** Medium | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/save-prompt ^
  -H "Content-Type: application/json" ^
  -d "{"name":"Test prompt","content":"Сгенерируй кейсы"}"
```

**Ожидаемый результат:** HTTP 200, возвращён `id`; запись в `data/prompts.json`.

---

### LIB-03: `POST /save-prompt` — без имени/контента
**Приоритет:** Medium | **Тип:** API

**Шаги:** `POST /save-prompt` с `{}` или без `name`/`content`.

**Ожидаемый результат:** HTTP 400, `VALIDATION_ERROR`.

---

### LIB-04: `DELETE /delete-prompt/<id>`
**Приоритет:** Medium | **Тип:** API

**Шаги:**
1. Создать промт (LIB-02), запомнить `id`.
2. `DELETE /delete-prompt/<id>`.

**Ожидаемый результат:** промт удалён из `data/prompts.json`; повторный GET не возвращает запись.

---

### LIB-05: UI — выбор сохранённого промта на process-ui
**Приоритет:** Medium | **Тип:** UI

**Шаги:**
1. На `/process-ui` открыть список сохранённых промтов (`process.prompts.*`).
2. Выбрать промт из LIB-02.

**Ожидаемый результат:** текст промта подставлен в textarea.

---

### LIB-06: UI — добавить промт из формы
**Приоритет:** Medium | **Тип:** UI

**Шаги:**
1. Ввести новый промт в форму.
2. Нажать «Сохранить в библиотеку» (или аналог UI).
3. Обновить страницу → выбрать из списка.

**Ожидаемый результат:** промт сохранён и доступен в списке.

---

### LIB-10: `GET /get-templates`
**Приоритет:** Medium | **Тип:** API

**Шаги:** `GET /get-templates`

**Ожидаемый результат:** HTTP 200, список из `data/templates_library.json`.

---

### LIB-11: `POST /save-template`
**Приоритет:** Medium | **Тип:** API

**Шаги:** `POST /save-template` с `name` и `content`.

**Ожидаемый результат:** шаблон сохранён, возвращён `id`.

---

### LIB-12: `DELETE /delete-template/<id>`
**Приоритет:** Medium | **Тип:** API

**Шаги:** `DELETE /delete-template/<id>` для шаблона из LIB-11.

**Ожидаемый результат:** запись удалена из JSON.

---

### LIB-13: UI — выбор шаблона вставляет в промт
**Приоритет:** Medium | **Тип:** UI

**Шаги:**
1. На `/process-ui` открыть список шаблонов (`process.templates.*`).
2. Выбрать шаблон.

**Ожидаемый результат:** содержимое шаблона вставлено в промт (в плейсхолдер или конец — см. LIB-14/15).

---

### LIB-14: Плейсхолдер `*Вставить шаблон*`
**Приоритет:** Medium | **Тип:** Integration

**Шаги:**
1. В промте оставить маркер `*Вставить шаблон*`.
2. Выбрать шаблон из библиотеки.

**Ожидаемый результат:** маркер заменён текстом шаблона.

---

### LIB-15: Шаблон без плейсхолдера — добавление в конец
**Приоритет:** Low | **Тип:** Integration

**Шаги:**
1. Промт **без** `*Вставить шаблон*`.
2. Выбрать шаблон.

**Ожидаемый результат:** текст шаблона добавлен в конец промта.

---

## 7) Learning loop (LRN)

### LRN-01: Confirm сохраняет learning example
**Приоритет:** High | **Тип:** Data

**Шаги:**
1. Зафиксировать `data/learning_examples.json` до теста.
2. TC-12 — confirm с оценкой «хорошо».
3. Снова открыть JSON.

**Ожидаемый результат:** новая запись с промтом и результатом.

---

### LRN-02: Reject сохраняет anti-example + feedback
**Приоритет:** High | **Тип:** Data

**Шаги:**
1. TC-13 — reject с комментарием.
2. Проверить `data/anti_examples.json` и `data/feedback.json`.

**Ожидаемый результат:** anti-example и feedback сохранены.

---

### LRN-10: `GET /learning-report`
**Приоритет:** Medium | **Тип:** API

**Шаги:** `GET /learning-report`

**Ожидаемый результат:** HTTP 200, JSON-отчёт о learning-цикле (или пустой шаблон).

---

### LRN-11: `POST /run-learning-cycle`
**Приоритет:** Medium | **Тип:** API

**Шаги:** `POST /run-learning-cycle`

**Ожидаемый результат:** HTTP 200; обновлён `data/learning_report.json`.

---

### LRN-20: `GET /get-anti-examples`
**Приоритет:** Low | **Тип:** API

**Шаги:** `GET /get-anti-examples`

**Ожидаемый результат:** массив anti-examples (после LRN-02 не пуст).

---

### LRN-21: `GET /get-feedback`
**Приоритет:** Low | **Тип:** API

**Шаги:** `GET /get-feedback`

**Ожидаемый результат:** массив отзывов пользователей.

---

### LRN-30: `POST /save-learning-example`
**Приоритет:** Medium | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/save-learning-example ^
  -H "Content-Type: application/json" ^
  -d "{"prompt":"p","result":"r"}"
```

**Ожидаемый результат:** HTTP 200; запись в learning_examples.

---

### LRN-31: `GET /get-learning-examples`
**Приоритет:** Medium | **Тип:** API

**Шаги:** `GET /get-learning-examples`

**Ожидаемый результат:** список примеров, включая из LRN-30.

---

### LRN-40: Few-shot влияет на следующий /process
**Приоритет:** Medium | **Тип:** Integration  
**Шаги:** confirm хороший результат → повторный /process с похожим промтом  
**Ожидаемый результат:** в `leopold_api_request.json` есть блок примеров.

---

## 8) Контексты проектов (CTX)

### CTX-01: `GET /get-project-contexts`
**Приоритет:** Medium | **Тип:** API

**Шаги:** `GET /get-project-contexts`

**Ожидаемый результат:** JSON со списком контекстов проектов.

---

### CTX-02: `POST /save-project-context` — создать/обновить
**Приоритет:** Medium | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/save-project-context ^
  -H "Content-Type: application/json" ^
  -d "{"project_id":"proj-test","context":"Описание домена"}"
```

**Ожидаемый результат:** контекст создан/обновлён в `data/project_contexts.json`.

---

### CTX-03: Автосоздание контекста при первом /process
**Приоритет:** Medium | **Тип:** Integration

**Шаги:**
1. Выбрать новый `project_id` на process-ui.
2. Запустить `/process`.
3. `GET /get-project-contexts`.

**Ожидаемый результат:** для project_id автоматически создан пустой/дефолтный контекст.

---

### CTX-04: UI — список project_id на process-ui
**Приоритет:** Low | **Тип:** UI

**Шаги:**
1. На `/process-ui` открыть выпадающий список проектов.
2. Сравнить с `GET /get-project-contexts`.

**Ожидаемый результат:** список project_id совпадает с API.

---

## 9) Парсинг документов (DOC)

### DOC-01: `POST /extract-text` — DOCX
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/extract-text ^
  -F "file=@DOC_MIXED.docx"
```

**Ожидаемый результат:** HTTP 200, `text` не пуст, метаданные таблиц при наличии.

---

### DOC-02: `POST /extract-text` — без файла
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/extract-text
```

**Ожидаемый результат:** HTTP 400, `error_code=FILE_NOT_FOUND`.

**Автотест:** `test_extract_text_without_file_returns_unified_error_contract`

---

### DOC-03: `POST /extract-text` — пустое имя файла
**Приоритет:** Medium | **Тип:** API

**Шаги:** `POST /extract-text` с файлом без имени (edge multipart).

**Ожидаемый результат:** 400 с понятной ошибкой, не 500.

---

### DOC-10: Таблицы в DOCX — мета для table engine
**Приоритет:** Critical | **Тип:** Integration

**Шаги:**
1. `POST /extract-text` с DOC_MIXED.
2. Запустить `/process` с тем же файлом.
3. Проверить table meta в debug request.

**Ожидаемый результат:** таблицы распознаны; table engine получает структуру для table-driven кейсов.

---

### DOC-11: PDF text extraction
**Приоритет:** High | **Тип:** Integration

**Шаги:** `POST /extract-text` с **PDF_SAMPLE**.

**Ожидаемый результат:** извлечённый текст читаемый, длина > 0.

---

### DOC-12: Markdown extraction
**Приоритет:** Medium | **Тип:** Integration

**Шаги:** `POST /extract-text` с **MD_SAMPLE**.

**Ожидаемый результат:** текст из markdown извлечён.

---

### DOC-13: TXT кодировки (utf-8, cp1251)
**Приоритет:** Medium | **Тип:** Integration

**Шаги:**
1. `POST /extract-text` с **TXT_SAMPLE** (UTF-8).
2. Повторить с **TXT_CP1251**.

**Ожидаемый результат:** оба файла читаются без кракозябр.

---

### DOC-14: `clean_text_for_api` — сохранение абзацев
**Приоритет:** Medium | **Тип:** Unit/Integration

**Шаги:**
1. Извлечь текст с двойными переносами абзацев.
2. Проверить payload в `leopold_api_request.json`.

**Ожидаемый результат:** абзацы не схлопнуты в одну строку (`clean_text_for_api` сохраняет структуру).

---

### DOC-15: Legacy `.doc` — тест-кейсы и предоценка
**Приоритет:** High | **Тип:** Integration  
**Шаги:**
1. `POST /extract-text` с DOC_OLD — success;
2. `POST /process` с requirements_file = DOC_OLD — без ошибки LibreOffice;
3. `POST /requirements-assessment/parse-document` с DOC_OLD — success.

**Ожидаемый результат:** текст извлечён во всех трёх сценариях; зависимость только от Python-пакета `sharepoint-to-text`.

---

## 10) Контракт ошибок API (ERR)

### ERR-00: Единый формат ошибки
**Приоритет:** Critical | **Тип:** Contract

**Шаги:**
1. Вызвать ERR-01, ERR-02, ERR-03, ERR-04, ERR-05.
2. Для каждого ответа проверить поля: `success=false`, `error_code`, `message` (или унифицированный формат).

**Ожидаемый результат:** единый контракт ошибок во всех endpoints.

**Автотест:** `test_api_error_contract.py`

---

### ERR-01: `POST /extract-text` без файла → FILE_NOT_FOUND
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/extract-text
```

**Ожидаемый результат:** HTTP 400, `error_code=FILE_NOT_FOUND`.

**Автотест:** `test_extract_text_without_file_returns_unified_error_contract`

---

### ERR-02: confirm/reject fake token → RESULT_NOT_FOUND
**Приоритет:** High | **Тип:** API

**Шаги:**
```bash
curl -s -X POST http://127.0.0.1:5000/confirm-result/bad-token
curl -s -X POST http://127.0.0.1:5000/reject-result/bad-token
```

**Ожидаемый результат:** для confirm/reject fake token — контракт без 500 (см. TC-21 для reject).

---

### ERR-03: download fake token → RESULT_NOT_FOUND
**Приоритет:** High | **Тип:** API

**Шаги:** `GET /download-result/fake-token`

**Ожидаемый результат:** HTTP 404, `RESULT_NOT_FOUND`.

**Автотест:** `test_api_error_contract.py`

---

### ERR-04: assessment download fake token → RESULT_NOT_FOUND
**Приоритет:** High | **Тип:** API

**Шаги:** `GET /requirements-assessment/download/fake-token`

**Ожидаемый результат:** HTTP 404, `RESULT_NOT_FOUND`.

---

### ERR-05: `/process` internal error → PROCESS_ERROR
**Приоритет:** High | **Тип:** API

**Шаги:**
1. Временно сломать конфиг (невалидный путь) или отправить `/process` без обязательных полей при mock ошибки.
2. Или использовать unit-тест с патчем исключения.

**Ожидаемый результат:** HTTP 500/400 с `error_code=PROCESS_ERROR`, не голый traceback клиенту.

---

### ERR-06: Assessment analyze без LEOPOLD_TOKEN → CONFIG_ERROR
**Приоритет:** High | **Тип:** API

**Предусловие:** убрать `LEOPOLD_TOKEN` из `.env`, перезапустить.

**Шаги:** `POST /requirements-assessment/analyze` с непустым текстом.

**Ожидаемый результат:** HTTP 500/503 с `error_code=CONFIG_ERROR`.

---

## 11) Leopold интеграция (LEO)

### LEO-01: Клиент тест-кейсов изолирован
**Приоритет:** High | **Тип:** Code review

**Шаги:**
1. Открыть `integrations/leopold_client.py`.
2. Проверить `DEFAULT_SYSTEM_PROMPT` — инструкции для CSV.
3. После TC-03 проверить логи с префиксом `leopold_api`.

**Ожидаемый результат:** клиент изолирован; DEBUG_PREFIX=`leopold_api`.

---

### LEO-02: Клиент предоценки изолирован
**Приоритет:** High | **Тип:** Code review

**Шаги:**
1. Открыть `integrations/leopold_assessment_client.py`.
2. Убедиться: `ASSESSMENT_SYSTEM_PROMPT` на русском; `build_assessment_prompt()` в том же файле.

**Ожидаемый результат:** клиент предоценки не импортирует CSV-промпт из leopold_client.

---

### LEO-03: Общий конфиг URL и токена
**Приоритет:** High | **Тип:** Config

**Шаги:**
1. Открыть `integrations/leopold_config.py`.
2. Проверить чтение `LEOPOLD_API_URL`, `LEOPOLD_TOKEN` из env.
3. Убедиться, что оба клиента импортируют config оттуда.

**Ожидаемый результат:** единый источник URL и токена.

---

### LEO-04: Retry на 502/503/504
**Приоритет:** Medium | **Тип:** Integration

**Шаги:**
1. На staging/mock вернуть HTTP 502 для одного запроса Leopold.
2. Запустить `/process`.

**Ожидаемый результат:** до 3 retry; при успехе на retry — process OK; логи фиксируют попытки.

---

### LEO-05: Таймаут длинного запроса
**Приоритет:** Low | **Тип:** Non-functional

**Шаги:**
1. Запустить analyze/process с очень большим документом.
2. Засечь время до таймаута клиента.

**Ожидаемый результат:** контролируемый timeout; сообщение об ошибке, не зависший UI навсегда.

---

## 12) CSV / parse engine (CSV)

### CSV-01: Запятые внутри Step
**Приоритет:** Critical | **Тип:** Unit

**Шаги:** `python -m pytest tests/test_csv_parser_golden.py -k comma -q`

**Ожидаемый результат:** PASS — запятые внутри Step не ломают колонки.

**Автотест:** `test_csv_parser_golden.py`

---

### CSV-02: Экранированные кавычки
**Приоритет:** Critical | **Тип:** Unit

**Шаги:** `python -m pytest tests/test_csv_parser_golden.py -q` (кейс escaped quotes).

**Ожидаемый результат:** PASS.

**Автотест:** golden fixtures

---

### CSV-03: Многострочный Step
**Приоритет:** Critical | **Тип:** Unit

**Шаги:** pytest golden — многострочный Step.

**Ожидаемый результат:** PASS; шаги не склеены.

**Автотест:** golden

---

### CSV-04: Дубли заголовка CSV
**Приоритет:** Medium | **Тип:** Unit

**Шаги:** pytest golden — дубли заголовка CSV в ответе ИИ.

**Ожидаемый результат:** парсер игнорирует дубликаты header.

**Автотест:** golden

---

### CSV-05: Fenced ```csv блок
**Приоритет:** Medium | **Тип:** Unit

**Шаги:** pytest golden — ответ в fenced ```csv блоке.

**Ожидаемый результат:** извлекается только содержимое блока.

**Автотест:** golden

---

### CSV-06: Fallback при битом CSV
**Приоритет:** High | **Тип:** Unit

**Шаги:** pytest golden — намеренно битый CSV → fallback parser.

**Ожидаемый результат:** частичный разбор или graceful degradation без crash.

**Автотест:** golden

---

### CSV-07: Генерация CSV — разделитель `;`
**Приоритет:** High | **Тип:** Integration

**Шаги:**
1. TC-12 — скачать CSV.
2. Открыть в текстовом редакторе первую строку.

**Ожидаемый результат:** разделитель полей `;` (точка с запятой), не запятая.

---

## 13) Хранилища данных (DATA)

### DATA-01: `data/prompts.json` — чтение/запись
**Приоритет:** Medium | **Тип:** Files

**Шаги:**
1. LIB-02 — сохранить промт.
2. Открыть `data/prompts.json` в редакторе.
3. Перезапустить приложение → `GET /get-prompts`.

**Ожидаемый результат:** JSON валиден; данные переживают рестарт.

---

### DATA-02: `data/templates_library.json`
**Приоритет:** Medium | **Тип:** Files

**Шаги:** аналог DATA-01 для `data/templates_library.json` через LIB-11.

**Ожидаемый результат:** чтение/запись шаблонов стабильна.

---

### DATA-03: `data/learning_examples.json` — лимит 30 записей
**Приоритет:** Low | **Тип:** Data

**Шаги:**
1. Добавить >30 learning examples (цикл LRN-30).
2. Проверить длину массива в `data/learning_examples.json`.

**Ожидаемый результат:** хранится не более 30 последних записей (FIFO/trim).

---

### DATA-04: `uploads/pending/` — токены тест-кейсов
**Приоритет:** Medium | **Тип:** Files

**Шаги:**
1. `/process` → получить `token`.
2. Проверить `uploads/pending/<token>.json`.

**Ожидаемый результат:** pending содержит preview CSV, metadata, `task_name`.

---

### DATA-05: `uploads/pending/requirements_assessment/` — токены предоценки
**Приоритет:** Medium | **Тип:** Files

**Шаги:**
1. RA-20 → получить assessment `token`.
2. Проверить `uploads/pending/requirements_assessment/<token>.json`.

**Ожидаемый результат:** pending с analysis и metadata.

---

### DATA-06: Docker volume `./data` и `./uploads`
**Приоритет:** High | **Тип:** Ops

**Шаги:**
1. `docker compose up -d`.
2. Создать промт и pending через UI.
3. `docker compose down` → `up` снова.
4. Проверить `data/` и `uploads/` на хосте.

**Ожидаемый результат:** volume `./data` и `./uploads` сохраняют данные между рестартами.

---

## 14) Автотесты pytest (AUTO)

### AUTO-01: Запуск всего набора
**Приоритет:** Critical | **Тип:** Automation

**Шаги:**
1. Из корня проекта выполнить:
```bash
python -m pytest -q tests/
```
2. При необходимости отдельно: `python tests/test_assessment_report.py`

**Ожидаемый результат:** все тесты PASS.

| Файл | Покрытие |
|------|----------|
| `test_api_smoke.py` | health, process, confirm, reject, download |
| `test_api_error_contract.py` | контракт ошибок |
| `test_csv_parser_golden.py` | парсер CSV |
| `test_assessment_report.py` | парсер предоценки Leopold, оценка времени, текстовый отчёт |

**Запуск без pytest:**
```bash
python tests/test_assessment_report.py
```

### AUTO-02: Покрытие НЕ автоматизировано (только manual)
**Приоритет:** Info | **Тип:** Coverage map

**Шаги:**
1. Запустить AUTO-01 и зафиксировать список PASS.
2. Сверить с перечнем ниже — для каждой группы выполнить **ручной** прогон из этого документа:
   - Auth UI: блок B (AUTH-*)
   - Предоценка E2E с Leopold: RA-20, RA-26, RA-34, HLD-RA-01
   - Навигация/sessionStorage: NAV-05, RA-19
   - Docker OPS: INF-02, DATA-06
   - LIB/LRN/CTX UI: блок E
   - Chunking: CHK-01..CHK-06

**Ожидаемый результат:** все перечисленные области покрыты ручными кейсами; нет «дыр» без PASS/SKIP в отчёте §17.

---

## 15) Нефункциональные (NFR)

### NFR-01: Большой документ (50+ страниц)
**Приоритет:** Medium | **Тип:** Load/UI

**Шаги:**
1. Загрузить ТЗ 50+ страниц (или CHK-02).
2. Дождаться preview.

**Ожидаемый результат:** UI не падает; возможен truncation preview, но process завершается или даёт понятную ошибку.

---

### NFR-02: `.env` не попадает в репозиторий
**Приоритет:** Critical | **Тип:** Security

**Шаги:**
1. Проверить `.gitignore` на наличие `.env`.
2. `git status` — `.env` не в индексе (если git используется).

**Ожидаемый результат:** секреты не коммитятся.

---

### NFR-03: Секреты не в debug JSON
**Приоритет:** High | **Тип:** Security

**Шаги:**
1. После `/process` открыть `uploads/debug/<run_id>/request.json`.

**Ожидаемый результат:** нет `LEOPOLD_TOKEN` и других секретов в plaintext.

---

### NFR-04: Параллельные вкладки / два пользователя localStorage
**Приоритет:** Low | **Тип:** UI

**Шаги:**
1. В двух вкладках войти под разными пользователями (localStorage).
2. В третьей — без входа.

**Ожидаемый результат:** каждая вкладка использует свой localStorage; нет перекрёстной подмены без перезагрузки.

---

## 16) Чеклист полного прогона

### Блок A — Smoke (30 мин)
- [ ] INF-01, NAV-01..03
- [ ] AUTH-07 (вход)
- [ ] TC-02 или TC-03 (с Leopold)
- [ ] RA-10, RA-20 (с Leopold)
- [ ] AUTO-01

### Блок B — Auth полный (45 мин)
- [ ] AUTH-01..08, AUTH-20..26, AUTH-30..32

### Блок C — Тест-кейсы (60 мин)
- [ ] TC-01..TC-15, TC-22..TC-25
- [ ] CHK-01..CHK-06 (при `CHUNKING_ENABLED=1`)
- [ ] HLD-TC-01..HLD-TC-03 (имена файлов и Name в CSV)

### Блок D — Предоценка (45 мин)
- [ ] RA-01..RA-27, RA-30..RA-36
- [ ] RA-14, RA-26 (DOC + оценка времени)
- [ ] HLD-RA-01 (имя файла выгрузки)

### Блок E — API и данные (30 мин)
- [ ] LIB-*, LRN-*, CTX-*, DOC-02, DOC-15

### Блок F — Парсер и ошибки (15 мин)
- [ ] CSV-01..CSV-06, ERR-00..ERR-05

### Блок G — Ops (опционально)
- [ ] INF-02, DATA-06, NFR-*

---

## 17) Шаблон отчёта о прогоне

```
Дата: ___________
Тестировщик: ___________
Сборка/коммит: ___________
Окружение: local / docker
LEOPOLD_TOKEN: задан / не задан

| Блок | PASS | FAIL | SKIP |
|------|------|------|------|
| INF  |      |      |      |
| NAV  |      |      |      |
| AUTH |      |      |      |
| TC   |      |      |      |
| CHK  |      |      |      |
| HLD  |      |      |      |
| RA   |      |      |      |
| LIB  |      |      |      |
| LRN  |      |      |      |
| ERR  |      |      |      |
| AUTO |      |      |      |

Замечания:
- 
```

---

## 18) Примечание о «100% покрытии»

Этот документ покрывает **100% реализованных** маршрутов, UI-потоков и файловых хранилищ проекта на дату документа.

**Литеральные 100%** (каждая ветка кода, каждый edge case Leopold API) требуют:
- расширения автотестов (auth E2E, assessment mock, LIB API);
- staging/mock для Leopold;
- CI pipeline с `pytest` + smoke UI (Playwright).

Текущее соотношение:
- **~20%** — автоматизировано (`pytest` + `test_assessment_report.py`)
- **~80%** — ручной регресс по этому чеклисту

---

## Связанные документы

- `docs/HIGH_LEVEL_DESIGN.md` — HLD: требования (FR/NFR), архитектура, матрица «требование → тест-кейс»
- `tests/QA_ASSISTANT_TEST_IT.xlsx` — единый файл для импорта в Test IT (генерация: `python tools/make_qa_test_xlsx.py`)
- `changes/CHANGES_2026-06-08_09.md` — сводка изменений 08–09.06
- `docs/MANUAL_REGRESSION_B.md` — детальные шаги блока B (тест-кейсы + auth)
- `docs/QA_TEST_PLAN.md` — стратегия тестирования
- `tests/fixtures/README.md` — golden-фикстуры для парсера
