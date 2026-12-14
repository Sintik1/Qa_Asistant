import math
import re
from collections import Counter

import pandas as pd


def tokenize_for_similarity(text):
    """Простая токенизация текста для similarity-поиска."""
    if not text:
        return []
    text = str(text).lower()
    return re.findall(r"[a-zа-я0-9_]+", text, flags=re.IGNORECASE)


def cosine_similarity_counts(counter_a, counter_b):
    """Косинусная близость между двумя TF-векторами."""
    if not counter_a or not counter_b:
        return 0.0
    common = set(counter_a.keys()) & set(counter_b.keys())
    dot_product = sum(counter_a[t] * counter_b[t] for t in common)
    norm_a = math.sqrt(sum(v * v for v in counter_a.values()))
    norm_b = math.sqrt(sum(v * v for v in counter_b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot_product / (norm_a * norm_b)


def age_days(timestamp_value):
    """Возраст записи в днях."""
    if not timestamp_value:
        return 9999
    try:
        ts = pd.Timestamp(timestamp_value)
        return max((pd.Timestamp.now() - ts).days, 0)
    except Exception:
        return 9999


def detect_project_style(prompt, requirements_text):
    text = f"{prompt or ''} {requirements_text or ''}".lower()
    if any(k in text for k in ["gherkin", "given", "when", "then", "bdd"]):
        return "BDD"
    if any(k in text for k in ["api", "rest", "http", "swagger", "postman"]):
        return "API"
    if any(k in text for k in ["security", "xss", "sql injection", "owasp"]):
        return "Security"
    return "Traditional"


def detect_project_technologies(prompt, requirements_text):
    text = f"{prompt or ''} {requirements_text or ''}".lower()
    technologies = []
    keywords_map = {
        "Selenium": ["selenium", "webdriver"],
        "Pytest": ["pytest"],
        "Postman": ["postman"],
        "REST": ["rest", "http"],
        "Playwright": ["playwright"],
        "Cypress": ["cypress"],
    }
    for tech_name, keys in keywords_map.items():
        if any(k in text for k in keys):
            technologies.append(tech_name)
    return technologies or ["N/A"]


def get_or_create_project_context(
    project_id,
    prompt="",
    requirements_text="",
    load_project_contexts_func=None,
    save_project_contexts_func=None,
):
    """Возвращает контекст проекта, создавая его при первом использовании."""
    project_id = (project_id or "default").strip() or "default"

    contexts = []
    if load_project_contexts_func:
        contexts = load_project_contexts_func() or []

    for ctx in contexts:
        if ctx.get("project_id") == project_id:
            return ctx

    new_ctx = {
        "project_id": project_id,
        "preferred_style": detect_project_style(prompt, requirements_text),
        "priority_distribution": {"Critical": 20, "High": 30, "Medium": 35, "Low": 15},
        "avg_steps": 5,
        "technologies": detect_project_technologies(prompt, requirements_text),
        "requests_count": 0,
        "quality_history": [],
        "last_used": pd.Timestamp.now().isoformat(),
    }
    contexts.append(new_ctx)
    if save_project_contexts_func:
        save_project_contexts_func(contexts)
    return new_ctx


def update_project_context_after_feedback(
    project_id,
    test_cases=None,
    quality_score=None,
    load_project_contexts_func=None,
    save_project_contexts_func=None,
):
    """Обновляет контекст проекта после подтверждения результата."""
    project_id = (project_id or "default").strip() or "default"
    contexts = []
    if load_project_contexts_func:
        contexts = load_project_contexts_func() or []
    changed = False

    for ctx in contexts:
        if ctx.get("project_id") != project_id:
            continue
        ctx["requests_count"] = int(ctx.get("requests_count", 0)) + 1
        ctx["last_used"] = pd.Timestamp.now().isoformat()
        if isinstance(quality_score, (int, float)):
            hist = ctx.get("quality_history", [])
            hist.append(float(quality_score))
            ctx["quality_history"] = hist[-50:]
        if test_cases:
            steps_per_case = []
            for tc in test_cases:
                raw_step = str(tc.get("Step", "") or "")
                parts = [p for p in re.split(r"[\n;]+", raw_step) if p.strip()]
                steps_per_case.append(max(len(parts), 1))
            if steps_per_case:
                new_avg = sum(steps_per_case) / len(steps_per_case)
                old_avg = float(ctx.get("avg_steps", 5))
                ctx["avg_steps"] = round((old_avg * 0.7) + (new_avg * 0.3), 2)
        changed = True
        break

    if changed and save_project_contexts_func:
        save_project_contexts_func(contexts)


def quality_check_input(prompt, requirements_text, templates_text):
    """Быстрая оценка качества входных данных (0-100)."""
    prompt_len = len(prompt or "")
    req_len = len(requirements_text or "")
    tpl_len = len(templates_text or "")
    issues = []
    recommendations = []

    prompt_score = min(prompt_len / 450, 1.0) * 40
    docs_score = min((req_len + tpl_len) / 7000, 1.0) * 35
    structure_score = 0
    quality_text = f"{prompt or ''} {requirements_text or ''}".lower()
    if any(k in quality_text for k in ["тест", "test", "qa"]):
        structure_score += 10
    if any(k in quality_text for k in ["приоритет", "priority", "critical", "high", "low"]):
        structure_score += 8
    if any(k in quality_text for k in ["csv", "name,status,step,expected result"]):
        structure_score += 7

    score = int(round(prompt_score + docs_score + structure_score))
    score = max(0, min(100, score))

    if prompt_len < 80:
        issues.append("Промт слишком короткий.")
        recommendations.append("Добавьте цель генерации, границы функционала и критерии качества.")
    if req_len < 200 and tpl_len < 120:
        issues.append("Недостаточно контекста из документов/шаблонов.")
        recommendations.append("Добавьте требования или шаблоны с примерами бизнес-сценариев.")
    if "противореч" in quality_text:
        issues.append("В тексте встречаются признаки противоречий.")
        recommendations.append("Уточните конфликтующие требования перед генерацией.")
    if not recommendations:
        recommendations.append("Входные данные достаточные для генерации качественных тест-кейсов.")

    return {"score": score, "issues": issues, "recommendations": recommendations}


def build_example_text(example):
    """Строка-репрезентация примера для similarity поиска."""
    return f"{example.get('prompt', '')} {example.get('requirements', '')} {example.get('templates', '')}"


def find_similar_examples(query_text, examples, top_k=10):
    """Возвращает top-k похожих примеров через косинусную близость TF."""
    query_tokens = tokenize_for_similarity(query_text)
    if not query_tokens or not examples:
        return []

    query_counter = Counter(query_tokens)
    scored = []
    for ex in examples:
        ex_tokens = tokenize_for_similarity(build_example_text(ex))
        ex_counter = Counter(ex_tokens)
        similarity = cosine_similarity_counts(query_counter, ex_counter)
        candidate = dict(ex)
        candidate["_similarity"] = round(float(similarity), 6)
        scored.append(candidate)

    scored.sort(key=lambda x: x.get("_similarity", 0), reverse=True)
    return scored[: max(top_k, 1)]


def weighted_example_score(example):
    """Итоговый вес примера для обучения:
    35% user_rating + 35% auto_quality + 15% freshness + 15% popularity.
    """
    user_rating = min(max(float(example.get("rating", 0)) / 10.0, 0.0), 1.0)
    auto_quality = min(max(float(example.get("success_rate", 0)), 0.0), 1.0)
    freshness = 1.0 - min(age_days(example.get("timestamp")) / 180.0, 1.0)
    popularity = min(math.log1p(float(example.get("usage_count", 0))) / math.log1p(25.0), 1.0)
    return user_rating * 0.35 + auto_quality * 0.35 + freshness * 0.15 + popularity * 0.15


def select_weighted_examples(similar_examples, top_k=3):
    candidates = []
    for ex in similar_examples:
        row = dict(ex)
        row["_weighted"] = weighted_example_score(ex)
        row["_final_score"] = row["_weighted"] * 0.8 + float(ex.get("_similarity", 0)) * 0.2
        candidates.append(row)
    candidates.sort(key=lambda x: x.get("_final_score", 0), reverse=True)
    return candidates[: max(top_k, 1)]


def build_few_shot_block_from_examples(
    examples,
    max_cases_per_example=4,
    max_step_len=220,
    max_expected_len=220,
    max_total_cases=10,
):
    if not examples:
        return ""
    lines = []
    lines.append("=== SMART EXAMPLES (используй как эталон формата) ===")
    lines.append("Формат ответа обязателен: Name,Status,Step,Expected Result")
    total_cases_added = 0
    for idx, ex in enumerate(examples, start=1):
        if total_cases_added >= max_total_cases:
            break
        lines.append(
            f"--- Пример {idx} | sim={ex.get('_similarity', 0):.3f} | score={ex.get('_final_score', 0):.3f} ---"
        )
        lines.append("Name,Status,Step,Expected Result")
        for tc in (ex.get("test_cases") or [])[:max_cases_per_example]:
            if total_cases_added >= max_total_cases:
                break
            name = str(tc.get("Name", "")).replace("\n", " ").strip()
            status = str(tc.get("Status", "Approved")).replace("\n", " ").strip() or "Approved"
            step = str(tc.get("Step", "")).replace("\n", " ").strip()
            expected = str(tc.get("Expected Result", "")).replace("\n", " ").strip()

            if len(step) > max_step_len:
                step = step[:max_step_len].rstrip() + "..."
            if len(expected) > max_expected_len:
                expected = expected[:max_expected_len].rstrip() + "..."

            lines.append(f"{name},{status},{step},{expected}")
            total_cases_added += 1
    lines.append("=== END SMART EXAMPLES ===")
    return "\n".join(lines)


def build_anti_examples_block(project_id, query_text, max_items=5, load_anti_examples_func=None):
    anti_examples = []
    if load_anti_examples_func:
        anti_examples = load_anti_examples_func() or []
    project_id = (project_id or "default").strip() or "default"

    candidates = []
    query_counter = Counter(tokenize_for_similarity(query_text))
    for anti in anti_examples:
        if anti.get("project_id", "default") != project_id:
            continue
        base = f"{anti.get('prompt', '')} {anti.get('requirements', '')} {anti.get('feedback', '')}"
        sim = cosine_similarity_counts(query_counter, Counter(tokenize_for_similarity(base)))
        row = dict(anti)
        row["_similarity"] = sim
        candidates.append(row)

    candidates.sort(key=lambda x: x.get("_similarity", 0), reverse=True)
    top = candidates[:max_items]

    if not top:
        return "", []

    error_patterns = []
    for anti in top:
        fb = str(anti.get("feedback", "")).strip()
        if fb:
            error_patterns.append(fb)
        for issue in anti.get("detected_issues", [])[:2]:
            if issue:
                error_patterns.append(str(issue))

    unique_patterns = []
    seen = set()
    for p in error_patterns:
        key = p.lower().strip()
        if not key or key in seen:
            continue
        seen.add(key)
        unique_patterns.append(p)

    block = "=== ANTI-EXAMPLES: ИЗБЕГАЙ ЭТИХ ОШИБОК ===\n"
    for p in unique_patterns[:8]:
        block += f"- {p}\n"
    block += "=== END ANTI-EXAMPLES ==="
    return block, unique_patterns[:8]


def build_project_context_block(project_context):
    if not project_context:
        return ""
    distribution = project_context.get("priority_distribution", {})
    distribution_text = ", ".join([f"{k}:{v}%" for k, v in distribution.items()]) if distribution else "N/A"
    technologies = ", ".join(project_context.get("technologies", []) or ["N/A"])
    return (
        "=== PROJECT CONTEXT ===\n"
        f"- project_id: {project_context.get('project_id', 'default')}\n"
        f"- preferred_style: {project_context.get('preferred_style', 'Traditional')}\n"
        f"- avg_steps_per_case: {project_context.get('avg_steps', 5)}\n"
        f"- priority_distribution (internal only, NOT for CSV Status): {distribution_text}\n"
        f"- technologies: {technologies}\n"
        "- csv_status_rule: always use Approved in the Status column\n"
        "=== END PROJECT CONTEXT ==="
    )


def build_smart_prompt_engine(
    base_prompt,
    requirements_text,
    templates_text,
    project_id,
    few_shot_mode="normal",
    chunk_context=None,
    load_learning_examples_func=None,
    load_anti_examples_func=None,
    load_project_contexts_func=None,
    save_project_contexts_func=None,
):
    """Главный процессор: quality + smart examples + anti-examples + context injector."""
    query_text = f"{base_prompt or ''} {requirements_text or ''} {templates_text or ''}".strip()
    quality = quality_check_input(base_prompt, requirements_text, templates_text)
    project_context = get_or_create_project_context(
        project_id,
        base_prompt,
        requirements_text,
        load_project_contexts_func=load_project_contexts_func,
        save_project_contexts_func=save_project_contexts_func,
    )

    all_examples = []
    if load_learning_examples_func:
        all_examples = load_learning_examples_func() or []
    filtered_examples = [ex for ex in all_examples if str(ex.get("project_id", "default")) == str(project_id)]
    if filtered_examples:
        all_examples = filtered_examples

    smart_examples_block = ""
    anti_examples_block, anti_patterns = "", []
    selected_examples = []

    if few_shot_mode != "chunk_light":
        similar_examples = find_similar_examples(query_text, all_examples, top_k=10)
        selected_examples_count = 2
        cases_per_example = 4
        if len(query_text) > 9000:
            selected_examples_count = 1
            cases_per_example = 3
        selected_examples = select_weighted_examples(similar_examples, top_k=selected_examples_count)
        smart_examples_block = build_few_shot_block_from_examples(
            selected_examples,
            max_cases_per_example=cases_per_example,
            max_total_cases=selected_examples_count * cases_per_example,
        )
        anti_examples_block, anti_patterns = build_anti_examples_block(
            project_id, query_text, max_items=3, load_anti_examples_func=load_anti_examples_func
        )
    else:
        anti_examples_block, anti_patterns = build_anti_examples_block(
            project_id, query_text, max_items=1, load_anti_examples_func=load_anti_examples_func
        )

    project_context_block = build_project_context_block(project_context)

    quality_block = (
        "=== INPUT QUALITY CHECK ===\n"
        f"- quality_score: {quality['score']}/100\n"
        f"- issues: {', '.join(quality['issues']) if quality['issues'] else 'none'}\n"
        f"- recommendations: {', '.join(quality['recommendations'])}\n"
        "=== END INPUT QUALITY CHECK ==="
    )

    generation_instruction = (
        "Сгенерируй тест-кейсы строго в CSV с заголовком Name,Status,Step,Expected Result. "
        "Никакого текста вне CSV. Не задавай уточняющих вопросов. "
        "В колонке Status для каждой строки указывай только Approved — "
        "не используй Critical, High, Medium, Low и другие значения. "
        "Если во входных данных есть таблицы с маркерами TABLE_*_START/TABLE_*_ROW_*, "
        "то для каждой таблицы создавай ОДИН тест-кейс, а проверки по строкам таблицы описывай как подшаги внутри поля Step."
    )
    if chunk_context:
        generation_instruction += (
            f"\n\nОбрабатывается фрагмент {chunk_context.get('index')}/"
            f"{chunk_context.get('total')}: «{chunk_context.get('title', '')}». "
            "Сгенерируй тест-кейсы ТОЛЬКО по этому фрагменту. "
            "Не дублируй кейсы из других разделов документа. "
            "Таблицы документа обрабатываются отдельно — не генерируй кейсы по строкам таблиц. "
            "Если есть блок REQUIREMENTS_IN_THIS_FRAGMENT, каждый кейс должен ссылаться на один или несколько ID "
            "из этого блока в начале Step в формате [REQ: <id>]. "
            "В колонке Name используй название раздела фрагмента, а не ID требования и не TABLE_*."
        )

    full_prompt = "\n\n".join(
        [
            base_prompt or "",
            quality_block,
            project_context_block,
            smart_examples_block,
            anti_examples_block,
            generation_instruction,
        ]
    ).strip()

    return {
        "full_prompt": full_prompt,
        "quality": quality,
        "project_context": project_context,
        "selected_examples": selected_examples,
        "anti_patterns": anti_patterns,
        "prompt_blocks": {
            "quality_block": quality_block,
            "project_context_block": project_context_block,
            "smart_examples_block": smart_examples_block,
            "anti_examples_block": anti_examples_block,
            "generation_instruction": generation_instruction,
        },
    }

