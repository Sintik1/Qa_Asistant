# ТЗ: обработка больших документов (чанкинг) для генерации тест-кейсов

Версия: 2026-06-10  
Статус: проектирование (код не реализован)  
Аудитория: разработка, QA-lead  
Контекст: команда 10+ человек, Leopold API, приоритет — качество тест-кейсов, таймаут ~20 мин на больших ТЗ.

---

## 1. Проблема

Сейчас `/process` отправляет в Leopold **один промпт** с полным текстом требований + шаблонами + few-shot + project context. На больших документах:

- растёт время генерации ответа;
- шлюз Leopold отдаёт **504 Gateway Timeout** (часто раньше client timeout);
- качество CSV падает (модель «теряет» структуру, дублирует заголовки, пропускает разделы).

В коде уже есть:

- маркер секций `<<<SECTION_BREAK>>>` при извлечении из DOCX/DOC (`core/doc_reader.py`, `core/doc_legacy_reader.py`);
- `split_text_into_chunks()` в `app.py` (деление по `\n\n`);
- `few_shot_mode="chunk_light"` в `build_smart_prompt_engine()` — урезанный few-shot для чанков;
- `build_table_driven_test_cases()` — локальная генерация кейсов по таблицам **без ИИ**;
- `remove_ai_table_row_cases()` + `consolidate_table_test_cases()` — антидубли по таблицам.

**Отключено:** реактивный чанкинг по 504 в `process_documents` (комментарий в `app.py` ~1492).

**Цель ТЗ:** включить **проактивный** чанкинг до запроса к Leopold и предсказуемую **склейку** результата.

---

## 2. Цели и не-цели

### Цели
1. Документы до ~N символов обрабатываться как сейчас (один запрос).
2. Большие документы — автоматически по частям **без падения по таймауту**.
3. Сохранить или улучшить качество CSV (меньше дублей, лучше покрытие разделов).
4. Таблицы по возможности **не отправлять в Leopold** (уже генерируются локально).
5. Preview показывает **откуда** взялся кейс (раздел / чанк / таблица).
6. Задел под сервер: асинхронный job (фаза 2).

### Не-цели (этот этап)
- Фоновая очередь Celery/RQ (описана как фаза 2).
- Чанкинг для модуля предоценки (отдельное ТЗ при необходимости).
- OCR / сканы PDF.
- Параллельные запросы к Leopold без лимита (риск DDoS своего API).

---

## 3. Пороги и режимы

### 3.1. Метрики размера (после `clean_text_for_api`)

| Метрика | Источник | Назначение |
|---------|----------|------------|
| `requirements_chars` | длина `requirements_text` | главный триггер |
| `requirements_sections` | `split("\n\n")` или по маркеру секций | число чанков |
| `tables_count` | `len(requirements_tables_meta)` | выделение table-driven |
| `prompt_chars` | длина `full_prompt` после `build_smart_prompt_engine` | финальная проверка |

### 3.2. Режимы обработки

| Режим | Условие | Поведение |
|-------|---------|-----------|
| `single` | `requirements_chars ≤ SINGLE_MAX` (**12 000**) | один запрос Leopold, как сейчас |
| `chunked` | `12 000 < requirements_chars ≤ 120 000` | проактивный чанкинг, последовательные запросы |
| `chunked_strict` | `requirements_chars > 120 000` (в т.ч. **~250 000**) | чанкинг + обязательный `chunk_light` + предупреждение в UI |
| `blocked` (опционально) | `requirements_chars > HARD_MAX` (**500 000**) | 400 «разбейте документ» — для 250k **не срабатывает** |

Константы вынести в `core/chunk_config.py` или `.env`.

### 3.2.1. Согласовано с заказчиком (2026-06-10)

| Вопрос | Решение |
|--------|---------|
| Префиксы `[Раздел X]` в Name | **Да, OK** для Jira |
| Лимит 12 чанков | **Недостаточно** для ТЗ ~250k символов → динамический лимит (см. §5.3) |
| Порог `SINGLE_MAX` 12 000 | **Оставляем**; большие ТЗ уходят в `chunked` / `chunked_strict` |

### 3.3. Когда включать чанкинг независимо от размера

- В промпте есть **> 1** логической секции (по `SECTION_BREAK` после извлечения).
- `tables_count ≥ 1` **и** нетабличный текст `> SINGLE_MAX / 2` → таблицы локально, текст чанками.

---

## 4. Пайплайн обработки (целевой)

```
Загрузка файла
    ↓
extract_text_and_tables_from_word()
    ├─ requirements_text
    └─ requirements_tables_meta
    ↓
[1] Выделение табличной части
    ├─ table_driven_cases = build_table_driven_test_cases(tables_meta)   # локально
    └─ prose_text = requirements_text без TABLE_BLOCK_* (см. §5.2)
    ↓
[2] Планирование чанков (ChunkPlan)
    ├─ режим: single | chunked | chunked_strict
    └─ список chunks[{id, title, text, char_count}]
    ↓
[3] Для каждого chunk (последовательно):
    ├─ build_smart_prompt_engine(..., few_shot_mode="chunk_light")
    ├─ simulate_neural_network_processing(chunk_prompt)
    ├─ parse → chunk_test_cases
    └─ пометить source_chunk_id / source_section_title
    ↓
[4] Склейка (Merge)
    ├─ all_cases = table_driven + chunk1 + chunk2 + ...
    ├─ dedupe_by_name_and_step()
    ├─ remove_ai_table_row_cases()
    ├─ consolidate_table_test_cases()  # при необходимости
    └─ normalize_names_with_section_prefix()
    ↓
[5] CSV + preview + сохранение в pending (token)
```

---

## 5. Разбиение на чанки

### 5.1. Приоритет границ (от лучших к худшим)

1. **Явный маркер** `<<<SECTION_BREAK>>>` — если при извлечении сохранять секции в списке, а не только склеивать в `\n\n` (рекомендуемое улучшение `doc_reader`: возвращать `sections: list[str]` дополнительно к `combined_text`).
2. **Двойной перенос** `\n\n` — текущая логика `split_text_into_chunks()`.
3. **Заголовки** — строки Heading / `^\d+[\.\)]\s+` / КАПС ≤ 120 символов (как в `doc_legacy_reader`).
4. **Жёсткая нарезка по символам** — только если секция всё ещё > `CHUNK_TARGET_CHARS` ( **10 000**).

### 5.2. Исключение таблиц из текста для Leopold

В `requirements_text` таблицы уже размечены:

```
TABLE_BLOCK_BEGIN_1
TABLE_1_START ; TABLE_1_COLUMNS: ...
TABLE_BLOCK_END_1
```

**Правило:** перед чанкингом удалить блоки `TABLE_BLOCK_BEGIN_N` … `TABLE_BLOCK_END_N` из `prose_text`, отправляемого в Leopold. Таблицы покрываются только `build_table_driven_test_cases()`.

В промпт для чанка добавить одну строку контекста:

> «Таблицы из документа обрабатываются отдельно; генерируй кейсы только по тексту этого раздела.»

### 5.3. Параметры чанкера

| Параметр | Значение | Описание |
|----------|----------|----------|
| `CHUNK_TARGET_CHARS` | **10 000** | целевой объём **прозы** в одном чанке (без таблиц) |
| `CHUNK_MIN_CHARS` | 1 500 | не создавать чанк меньше (склеить с соседним) |
| `CHUNK_MAX_COUNT` | **динамический** | см. формулу ниже; потолок **40** |
| `CHUNK_MAX_COUNT_CAP` | **40** | абсолютный максимум запросов к Leopold за один `/process` |
| `MAX_PROMPT_CHARS` | 20 000 | если `full_prompt` больше — урезать few-shot / шаблон |

**Формула числа чанков:**

```
prose_chars = длина текста после удаления TABLE_BLOCK_*
planned_chunks = ceil(prose_chars / CHUNK_TARGET_CHARS)
chunks_total = min(planned_chunks, CHUNK_MAX_COUNT_CAP)
```

Если `planned_chunks > CHUNK_MAX_COUNT_CAP` — в UI warning: «документ обрезан по лимиту чанков; увеличьте CHUNK_MAX_COUNT_CAP или разбейте ТЗ».

### 5.3.1. Что входит в один чанк (ответ на вопрос QA)

В **один запрос** к Leopold попадает не весь документ, а **сборка**:

| Часть промпта | Ориентировочный размер | Содержание |
|---------------|------------------------|------------|
| Служебные блоки | ~2 000–4 000 симв. | quality check (кратко), project context (сокращ.), instruction, «фрагмент 3/22» |
| Промпт пользователя | как в форме | базовый промпт (тот же на все чанки) |
| Шаблоны | 0–5 000 симв. | `templates_text` — **только в 1-м чанке** или сокращённая ссылка в остальных |
| **Текст требований чанка** | **~10 000 симв.** | один или несколько связанных разделов прозы |
| few-shot (`chunk_light`) | ~0–2 000 | 0–1 пример, урезанный |

**Итого на запрос:** ориентир **12 000–16 000** символов промпта — укладывается в лимиты шлюза лучше, чем 250 000 за раз.

**Не входит в чанк (обрабатывается отдельно):**
- все `TABLE_BLOCK_*` → `build_table_driven_test_cases()` без Leopold;
- остальные разделы документа — другими чанками.

### 5.3.2. Оценка для ТЗ ~250 000 символов

Допущение: после вырезания таблиц остаётся **~70%** прозы ≈ **175 000** символов.

| `CHUNK_TARGET_CHARS` | Число чанков | Укладывается в cap=40? |
|--------------------|--------------|-------------------------|
| 8 000 | ~22 | да |
| **10 000** | **~18** | **да** (рекомендуем) |
| 12 000 | ~15 | да |

При **250k без таблиц** (вся проза): `ceil(250000/10000) = 25` чанков — тоже в пределах cap **40**.

При **250k с большими таблицами** (50% таблицы): ~12–15 чанков на прозу + table-driven кейсы локально.

**Время:** при ~3–8 мин на чанк → 18 чанков ≈ **54–144 мин** в синхронном режиме → **обязательна фаза 2 (job + прогресс)** для таких документов.

Алгоритм (псевдокод):

```
sections = split_by_section_break_or_paragraphs(prose_text)
chunks = []
buffer = []
buffer_len = 0

for sec in sections:
    if len(sec) > CHUNK_TARGET_CHARS:
        flush(buffer)
        chunks += hard_split(sec, CHUNK_TARGET_CHARS)
        continue
    if buffer_len + len(sec) > CHUNK_TARGET_CHARS and buffer:
        chunks.append(join(buffer))
        buffer = [sec]
        buffer_len = len(sec)
    else:
        buffer.append(sec)
        buffer_len += len(sec)
flush(buffer)
chunks = merge_tiny_chunks(chunks, CHUNK_MIN_CHARS)
chunks = chunks[:CHUNK_MAX_COUNT]
```

### 5.4. Заголовок чанка

Для каждого чанка вычислить `chunk_title`:

- первая строка секции, если похожа на заголовок;
- иначе `Раздел {i+1}`.

Использовать в промпте и в префиксе `Name` кейсов (§6.3).

---

## 6. Промпт для чанка

### 6.1. Отличия от single-режима

| Блок промпта | single | chunk |
|--------------|--------|-------|
| few-shot | до 2 примеров × 4 кейса | `chunk_light`: 0 примеров или 1×2 |
| anti-examples | до 3 | до 1 |
| project context | полный | сокращённый (id, style) |
| текст требований | весь документ | **только чанк** |
| instruction | общий | + «только этот раздел», «не дублируй другие разделы» |

Использовать существующий `few_shot_mode="chunk_light"` в `build_smart_prompt_engine()`.

### 6.2. Шаблон дополнения к generation_instruction

```
Обрабатывается фрагмент {chunk_index}/{chunk_total}: «{chunk_title}».
Сгенерируй тест-кейсы ТОЛЬКО по этому фрагменту.
Не повторяй кейсы из других разделов документа.
```

### 6.3. Именование кейсов после склейки

Чтобы в CSV не было 5 одинаковых `Name: Проверка авторизации`:

- если `Name` не содержит `chunk_title` — префикс: `[{chunk_title}] {Name}`;
- для table-driven префикс не нужен (уже есть `section_title: table_title`).

---

## 7. Склейка тест-кейсов

### 7.1. Порядок объединения

```
merged = []
merged += table_driven_cases          # всегда первыми
for chunk in chunks_in_order:
    merged += chunk.cases
merged = dedupe_merged(merged)
merged = remove_ai_table_row_cases(merged, tables_meta)
merged = consolidate_table_test_cases(merged, tables_meta)  # опционально
```

### 7.2. Дедупликация `dedupe_merged`

Ключ дубликата (нормализованный):

```
normalize(name) + "|" + normalize(step) + "|" + normalize(expected)
```

Правила:

- при конфликте оставлять кейс **с более длинным Step** (более информативный);
- кейсы со `Status=Error` не удалять автоматически — показывать в preview.

### 7.3. Конфликты имён между чанками

Если два чанка дали кейсы с одинаковым `Name`, но разным `Step`:

- **не сливать** в один кейс автоматически;
- оставить две записи с разными префиксами `[Раздел A]` / `[Раздел B]`;
- в preview — предупреждение «возможное дублирование названий».

### 7.4. Пустые чанки

Если Leopold вернул 0 кейсов или только Error для чанка:

- записать в `chunk_warnings[]`;
- остальные чанки не отменять;
- в preview: жёлтый блок «Раздел 3: не удалось сгенерировать кейсы».

---

## 8. Обработка ошибок и таймаутов

### 8.1. На уровне чанка

| Ситуация | Действие |
|----------|----------|
| 504 / timeout на чанке | retry 1 раз с `CHUNK_TARGET_CHARS / 2`; при повторном fail — пропустить чанк + warning |
| пустой ответ | warning, продолжить |
| битый CSV | parse fallback + warning |
| все чанки failed | 502 с `error_code=CHUNK_ALL_FAILED`, сохранить debug |

### 8.2. Не возвращаться к «одному огромному запросу»

Реактивный чанкинг по 504 для всего документа **не восстанавливать** — только проактивный план.

### 8.3. Логирование

В `uploads/debug/<run_id>/` добавить:

| Файл | Содержимое |
|------|------------|
| `chunk_plan.json` | режим, пороги, список чанков (title, chars) |
| `chunk_{i}_prompt.txt` | промпт чанка |
| `chunk_{i}_raw_ai.txt` | сырой ответ |
| `chunk_{i}_cases.json` | распарсенные кейсы |
| `merge_report.json` | дедуп, warnings, итоговое число |

---

## 9. API и UI

### 9.1. Фаза 1 (синхронная, минимальные изменения API)

`POST /process` по-прежнему ждёт завершения, но:

**Расширить JSON-ответ:**

```json
{
  "success": true,
  "token": "...",
  "run_id": "...",
  "processing": {
    "mode": "chunked",
    "chunks_total": 5,
    "chunks_ok": 4,
    "chunks_failed": 1,
    "table_driven_cases": 42,
    "ai_cases": 28,
    "warnings": ["Раздел 4: timeout, пропущен"]
  },
  "preview": "..."
}
```

**UI (`index.html`):**

- во время обработки: «Генерация: раздел 2 из 5…» (если фронт опрашивает — см. фазу 2; в фазе 1 достаточно индикатора «обработка может занять до N минут»);
- после ответа: сводка `processing` над preview;
- в preview помечать строки: `[Таблица]` / `[Раздел: …]` (опционально колонка или префикс в Name).

### 9.2. Фаза 2 (асинхронная, для сервера)

```
POST /process        → 202 { job_id, run_id }
GET  /process/status/<job_id>  → { state, chunk_current, chunk_total, percent }
GET  /process/result/<job_id>  → тот же payload, что сейчас /process
POST /process/cancel/<job_id>
```

Хранение job: `uploads/jobs/<job_id>.json` (позже — Redis/БД).

---

## 10. Изменения по модулям (план реализации)

### Новые файлы
| Модуль | Ответственность |
|--------|-----------------|
| `core/chunk_config.py` | константы, чтение из env |
| `core/chunk_planner.py` | `build_chunk_plan(prose_text, tables_meta) → ChunkPlan` |
| `core/chunk_processor.py` | цикл запросов Leopold, merge, warnings |
| `core/text_sections.py` | split по SECTION_BREAK, strip TABLE_BLOCK |

### Правки существующих
| Модуль | Правка |
|--------|--------|
| `core/doc_reader.py` | опционально возвращать `sections: list[str]` до склейки |
| `app.py` `process_documents` | вызов chunk_processor вместо одного `simulate_neural_network_processing` |
| `core/prompt_builder.py` | `build_chunk_prompt(base, chunk, meta)` — обёртка над smart engine |
| `templates/index.html` | отображение `processing` |
| `tests/test_chunk_planner.py` | unit-тесты нарезки |
| `tests/test_chunk_merge.py` | unit-тесты дедупа |

### Не трогать на фазе 1
- `integrations/leopold_assessment_client.py`
- предоценка требований

---

## 11. Тестирование

### Unit
- документ 5 000 символов → режим `single`, 1 чанк;
- документ 50 000 символов, 8 секций → 6–8 чанков, ни один < `CHUNK_MIN_CHARS`;
- документ с 2 таблицами → `prose_text` без `TABLE_BLOCK_*`, `table_driven_cases` = сумма строк;
- два чанка с одинаковым Name/Step → один остаётся после dedupe;
- chunk_light → few-shot не более 1 примера (mock prompt builder).

### Integration (mock Leopold)
- 3 чанка → 3 вызова API → merged CSV > сумма отдельных минус дедуп;
- один чанк 504 → warnings, остальные в CSV.

### Manual (регресс)
- добавить в `FULL_REGRESSION.md`: **TC-16** — большой DOC_MIXED, режим chunked, нет 504;
- зафиксировать эталонный «большой» файл в `tests/fixtures/docs/` (без секретов).

---

## 12. Риски и митигация

| Риск | Митигация |
|------|-----------|
| 12 запросов подряд = долго | прогресс в UI; фаза 2 — job; cap **40** чанков; оценка времени в UI |
| дубли между чанками | dedupe + префиксы Name |
| потеря кейсов на границе секций | резать только по SECTION_BREAK / абзацам, не по середине предложения |
| Leopold генерирует табличные кейсы повторно | `remove_ai_table_row_cases` |
| рост стоимости API | table-driven без ИИ; chunk_light |

---

## 13. Порядок внедрения (спринты)

### Спринт 1 — основа
1. `chunk_config` + `chunk_planner` + тесты нарезки.
2. Strip TABLE_BLOCK из prose.
3. Интеграция в `/process` для режима `chunked` (без UI, только debug JSON).

### Спринт 2 — качество и UX
4. Merge + dedupe + warnings.
5. UI сводка `processing`.
6. Документация + TC-16 в регрессе.

### Спринт 3 — сервер
7. Job API + polling.
8. Лимит параллелизма (опционально 2 чанка одновременно, если API разрешит).

---

## 14. Критерии приёмки

1. Документ **30+ страниц** (или > 12 000 символов прозы) обрабатывается без единого 504 на всём документе.
2. В CSV присутствуют кейсы из **всех крупных разделов** (выборочная проверка QA).
3. Табличные требования покрыты **table-driven** кейсами без дублей от ИИ.
4. Preview показывает режим `chunked` и число успешных/неуспешных чанков.
5. Debug-папка `uploads/debug/<run_id>/` содержит `chunk_plan.json` и артефакты по чанкам.
6. Малые документы (< порога) работают как раньше (регресс TC-02/TC-03).

---

## 15. Решения по открытым вопросам (согласовано 2026-06-10)

| # | Вопрос | Решение |
|---|--------|---------|
| 1 | Префиксы `[Раздел X]` в Name для Jira | **Да, OK** |
| 2 | Лимит чанков | **Динамический** до **40**; при 250k прозы ≈ **18–25** чанков по **10 000** симв. на чанк |
| 3 | Порог `SINGLE_MAX` 12 000 | **Оставляем**; ТЗ 250k идут в `chunked_strict` |
| 4 | Параллельные запросы к Leopold | *не согласовано* — фаза 1 только последовательно |

### Остаётся согласовать

- **Параллельность:** 1 или 2 чанка одновременно (если политика API разрешит).
- **Фаза 2 job:** для 15+ чанков синхронный `/process` неудобен — приоритет после спринта 1.

---

## Связанные документы

- `docs/PROJECT_SUMMARY.md` — общий поток
- `docs/STATUS.md` — история отключения чанкинга по 504
- `core/prompt_builder.py` — `chunk_light`
- `core/table_engine.py` — table-driven
- `tests/FULL_REGRESSION.md` — ручной регресс
