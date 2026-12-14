# app.py
from flask import Flask, render_template, request, send_file, jsonify, redirect
from integrations.logs_analysis_client import analyze_log
from integrations.leopold_config import require_leopold_token
import os
import docx
import pandas as pd
from io import BytesIO
import json
import re
import csv
import requests
import uuid
import math
from collections import Counter
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
import shutil
import tempfile
import time
import random
from werkzeug.utils import secure_filename
# Загружаем .env до импорта Leopold-клиентов (leopold_config тоже вызывает load_dotenv)
try:
    from dotenv import load_dotenv
    _env_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if os.path.isfile(_env_file):
        load_dotenv(_env_file, override=True)
except ImportError:
    pass

from integrations.leopold_config import leopold_config_status
from integrations.leopold_client import call_leopold_api as call_leopold_api_client
from integrations.leopold_assessment_client import call_leopold_assessment_api as call_leopold_assessment_api_client
from core.parse_engine import (
    parse_ai_response_to_test_cases as parse_ai_response_to_test_cases_core,
    parse_csv_line_flexible as parse_csv_line_flexible_core,
    extract_test_cases_from_text as extract_test_cases_from_text_core,
    get_fallback_test_cases as get_fallback_test_cases_core,
)
from core.table_engine import (
    consolidate_table_test_cases as consolidate_table_test_cases_core,
    build_table_driven_test_cases as build_table_driven_test_cases_core,
    remove_ai_table_row_cases as remove_ai_table_row_cases_core,
)
from core.doc_reader import (
    extract_text_from_docx as extract_text_from_docx_core,
    iter_block_items as iter_block_items_core,
    extract_text_and_tables_from_docx as extract_text_and_tables_from_docx_core,
    extract_table_text as extract_table_text_core,
)
from core.csv_writer import generate_csv as generate_csv_core
from core.prompt_builder import (
    build_smart_prompt_engine as build_smart_prompt_engine_core,
    update_project_context_after_feedback as update_project_context_after_feedback_core,
)
from core.document_loader import (
    extract_document_text,
    extract_text_and_tables_from_word,
    extract_text_from_word_document,
    is_supported_document,
    legacy_doc_reader_status,
)
from core.chunk_processor import generate_test_cases_chunked
from core.chunk_planner import build_chunk_plan
from core.chunk_merge import dedupe_test_cases, filter_incomplete_test_cases, group_test_cases_by_name
from core import chunk_config
from core.coverage_index import build_requirement_index
from core.coverage_matcher import (
    annotate_cases_with_requirement_ids,
    build_coverage_report,
)
from core.text_sanitizer import sanitize_document_text
from core.text_sections import (
    clean_prompt_artifacts_from_body,
    extract_prose_from_requirements,
    split_prompt_shell_and_body,
)
from core.download_names import (
    build_assessment_download_filename,
    build_test_cases_download_filename,
    resolve_task_name,
)
from core.assessment_report import (
    generate_json_report,
    generate_text_report,
    generate_docx_report,
    generate_pdf_report,
)
from core.requirements_assessment import (
    CLASSIFICATION_SECTION_TITLES,
    ISSUE_SECTION_TITLES,
    parse_assessment_response,
)


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')

app = Flask(__name__)

# Путь для хранения загруженных файлов
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

# Папка для временных результатов перед подтверждением пользователем
PENDING_FOLDER = os.path.join(UPLOAD_FOLDER, 'pending')
os.makedirs(PENDING_FOLDER, exist_ok=True)

RA_PENDING_FOLDER = os.path.join(PENDING_FOLDER, 'requirements_assessment')
os.makedirs(RA_PENDING_FOLDER, exist_ok=True)

def _temporary_upload_path(file_storage, prefix, run_id):
    original_name = getattr(file_storage, "filename", "") or "document"
    safe_name = secure_filename(original_name)
    if not safe_name:
        ext = os.path.splitext(original_name)[1]
        safe_name = f"document{ext}" if ext else "document"
    return os.path.join(UPLOAD_FOLDER, f"{prefix}_{run_id}_{safe_name}")


def _save_upload_temporarily(file_storage, prefix, run_id):
    path = _temporary_upload_path(file_storage, prefix, run_id)
    file_storage.save(path)
    try:
        file_storage.stream.close()
    except Exception:
        pass
    return path


def _delete_temp_file(path, log_fn=None):
    if not path:
        return
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception as cleanup_err:
        if log_fn:
            log_fn(f"Не удалось удалить временный файл {path}: {cleanup_err}")


# Путь для хранения сохраненных промтов
PROMPTS_FILE = os.path.join(DATA_DIR, 'prompts.json')

# Путь для хранения примеров обучения (для few-shot learning)
LEARNING_EXAMPLES_FILE = os.path.join(DATA_DIR, 'learning_examples.json')
# Путь для хранения пользовательских шаблонов промта
TEMPLATES_LIBRARY_FILE = os.path.join(DATA_DIR, 'templates_library.json')
# Путь для хранения отклоненных результатов (anti-examples)
ANTI_EXAMPLES_FILE = os.path.join(DATA_DIR, 'anti_examples.json')
# Путь для хранения пользовательского feedback
FEEDBACK_FILE = os.path.join(DATA_DIR, 'feedback.json')
# Путь для хранения контекстов проектов
PROJECT_CONTEXTS_FILE = os.path.join(DATA_DIR, 'project_contexts.json')
# Путь для хранения отчета continual learning
LEARNING_REPORT_FILE = os.path.join(DATA_DIR, 'learning_report.json')

# Настройки API ИИ - используется только Леопольд
AI_PROVIDER = 'leopold'  # Используется только нейросеть Леопольд
def ensure_json_storage():
    """Гарантирует существование файлов-хранилищ."""
    defaults = {
        PROMPTS_FILE: [],
        LEARNING_EXAMPLES_FILE: [],
        TEMPLATES_LIBRARY_FILE: [],
        ANTI_EXAMPLES_FILE: [],
        FEEDBACK_FILE: [],
        PROJECT_CONTEXTS_FILE: [],
    }
    for file_path, default_value in defaults.items():
        try:
            if not os.path.exists(file_path):
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(default_value, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Не удалось инициализировать {file_path}: {e}")


ensure_json_storage()


def api_error_response(error_code, message, status_code=500, run_id=None, details=None):
    """Единый контракт ошибок API.
    Формат: error_code/message/run_id/details (+ error для обратной совместимости).
    """
    rid = run_id or uuid.uuid4().hex[:12]
    payload = {
        "success": False,
        "error_code": str(error_code),
        "message": str(message),
        "run_id": rid,
        "error": str(message)  # backward compatibility для текущего фронта
    }
    if details is not None:
        payload["details"] = details
    return jsonify(payload), status_code


# Функция для отправки запроса в Леопольд
def call_leopold_api(prompt, *, debug_request_path=None, debug_response_path=None, chunk_mode=False):
    """Обертка: генерация тест-кейсов → integrations.leopold_client."""
    return call_leopold_api_client(
        prompt,
        clean_text_for_api=clean_text_for_api,
        upload_folder=UPLOAD_FOLDER,
        debug_request_path=debug_request_path,
        debug_response_path=debug_response_path,
        chunk_mode=chunk_mode,
    )


def call_leopold_assessment_api(document_text, language="auto"):
    """Обертка: предоценка требований → integrations.leopold_assessment_client."""
    return call_leopold_assessment_api_client(
        document_text,
        language=language,
        clean_text_for_api=clean_text_for_api,
        upload_folder=UPLOAD_FOLDER,
    )

def load_prompts():
    """Загрузка сохраненных промтов из файла"""
    try:
        if os.path.exists(PROMPTS_FILE):
            with open(PROMPTS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        else:
            # Возвращаем стандартные промты, если файл отсутствует
            default_prompts = [
                {
                    "id": 1,
                    "name": "Стандартный промт для тестирования",
                    "content": "Создай тест-кейсы для проверки функциональности системы согласно требованиям."
                },
                {
                    "id": 2,
                    "name": "Промт для веб-приложения",
                    "content": "Генерируй тест-кейсы для веб-интерфейса с акцентом на пользовательский опыт."
                }
            ]
            save_prompts(default_prompts)
            return default_prompts
    except Exception as e:
        print(f"Ошибка при загрузке промтов: {e}")
        return []

def save_prompts(prompts):
    """Сохранение промтов в файл"""
    try:
        with open(PROMPTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(prompts, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Ошибка при сохранении промтов: {e}")


def load_templates_library():
    """Загрузка пользовательских шаблонов промта"""
    try:
        if os.path.exists(TEMPLATES_LIBRARY_FILE):
            with open(TEMPLATES_LIBRARY_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        return []
    except Exception as e:
        print(f"Ошибка при загрузке шаблонов: {e}")
        return []


def save_templates_library(templates):
    """Сохранение пользовательских шаблонов промта"""
    try:
        with open(TEMPLATES_LIBRARY_FILE, 'w', encoding='utf-8') as f:
            json.dump(templates, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Ошибка при сохранении шаблонов: {e}")


def load_json_list_file(file_path):
    """Унифицированная загрузка списка из JSON файла."""
    try:
        if os.path.exists(file_path):
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        return []
    except Exception as e:
        print(f"Ошибка при загрузке файла {file_path}: {e}")
        return []


def save_json_list_file(file_path, data):
    """Унифицированное сохранение списка в JSON файл."""
    try:
        if not isinstance(data, list):
            data = []
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Ошибка при сохранении файла {file_path}: {e}")


def load_anti_examples():
    return load_json_list_file(ANTI_EXAMPLES_FILE)


def save_anti_examples(examples):
    save_json_list_file(ANTI_EXAMPLES_FILE, examples)


def load_feedback():
    return load_json_list_file(FEEDBACK_FILE)


def save_feedback(items):
    save_json_list_file(FEEDBACK_FILE, items)


def load_project_contexts():
    return load_json_list_file(PROJECT_CONTEXTS_FILE)


def save_project_contexts(items):
    save_json_list_file(PROJECT_CONTEXTS_FILE, items)


def save_learning_report(report):
    try:
        with open(LEARNING_REPORT_FILE, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Ошибка при сохранении learning report: {e}")


def load_learning_report():
    try:
        if os.path.exists(LEARNING_REPORT_FILE):
            with open(LEARNING_REPORT_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        return {}
    except Exception as e:
        print(f"Ошибка при загрузке learning report: {e}")
        return {}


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
    if any(k in text for k in ['gherkin', 'given', 'when', 'then', 'bdd']):
        return 'BDD'
    if any(k in text for k in ['api', 'rest', 'http', 'swagger', 'postman']):
        return 'API'
    if any(k in text for k in ['security', 'xss', 'sql injection', 'owasp']):
        return 'Security'
    return 'Traditional'


def detect_project_technologies(prompt, requirements_text):
    text = f"{prompt or ''} {requirements_text or ''}".lower()
    technologies = []
    keywords_map = {
        'Selenium': ['selenium', 'webdriver'],
        'Pytest': ['pytest'],
        'Postman': ['postman'],
        'REST': ['rest', 'http'],
        'Playwright': ['playwright'],
        'Cypress': ['cypress'],
    }
    for tech_name, keys in keywords_map.items():
        if any(k in text for k in keys):
            technologies.append(tech_name)
    return technologies or ['N/A']


def get_or_create_project_context(project_id, prompt="", requirements_text=""):
    """Возвращает контекст проекта, создавая его при первом использовании."""
    project_id = (project_id or 'default').strip() or 'default'
    contexts = load_project_contexts()
    for ctx in contexts:
        if ctx.get('project_id') == project_id:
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
    save_project_contexts(contexts)
    return new_ctx


def update_project_context_after_feedback(project_id, test_cases=None, quality_score=None):
    """Обертка над core.prompt_builder.update_project_context_after_feedback."""
    return update_project_context_after_feedback_core(
        project_id,
        test_cases=test_cases,
        quality_score=quality_score,
        load_project_contexts_func=load_project_contexts,
        save_project_contexts_func=save_project_contexts,
    )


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
    if any(k in quality_text for k in ['тест', 'test', 'qa']):
        structure_score += 10
    if any(k in quality_text for k in ['приоритет', 'priority', 'critical', 'high', 'low']):
        structure_score += 8
    if any(k in quality_text for k in ['csv', 'name,status,step,expected result']):
        structure_score += 7

    score = int(round(prompt_score + docs_score + structure_score))
    score = max(0, min(100, score))

    if prompt_len < 80:
        issues.append("Промт слишком короткий.")
        recommendations.append("Добавьте цель генерации, границы функционала и критерии качества.")
    if req_len < 200 and tpl_len < 120:
        issues.append("Недостаточно контекста из документов/шаблонов.")
        recommendations.append("Добавьте требования или шаблоны с примерами бизнес-сценариев.")
    if 'противореч' in quality_text:
        issues.append("В тексте встречаются признаки противоречий.")
        recommendations.append("Уточните конфликтующие требования перед генерацией.")
    if not recommendations:
        recommendations.append("Входные данные достаточные для генерации качественных тест-кейсов.")

    return {
        "score": score,
        "issues": issues,
        "recommendations": recommendations,
    }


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
        candidate['_similarity'] = round(float(similarity), 6)
        scored.append(candidate)

    scored.sort(key=lambda x: x.get('_similarity', 0), reverse=True)
    return scored[:max(top_k, 1)]


def weighted_example_score(example):
    """Итоговый вес примера для обучения:
    35% user_rating + 35% auto_quality + 15% freshness + 15% popularity.
    """
    user_rating = min(max(float(example.get('rating', 0)) / 10.0, 0.0), 1.0)
    auto_quality = min(max(float(example.get('success_rate', 0)), 0.0), 1.0)
    freshness = 1.0 - min(age_days(example.get('timestamp')) / 180.0, 1.0)
    popularity = min(math.log1p(float(example.get('usage_count', 0))) / math.log1p(25.0), 1.0)
    return (
        user_rating * 0.35
        + auto_quality * 0.35
        + freshness * 0.15
        + popularity * 0.15
    )


def select_weighted_examples(similar_examples, top_k=3):
    candidates = []
    for ex in similar_examples:
        row = dict(ex)
        row['_weighted'] = weighted_example_score(ex)
        # Слегка учитываем similarity, чтобы не выбирать только "старых лидеров"
        row['_final_score'] = row['_weighted'] * 0.8 + float(ex.get('_similarity', 0)) * 0.2
        candidates.append(row)
    candidates.sort(key=lambda x: x.get('_final_score', 0), reverse=True)
    return candidates[:max(top_k, 1)]


def build_few_shot_block_from_examples(
    examples,
    max_cases_per_example=4,
    max_step_len=220,
    max_expected_len=220,
    max_total_cases=10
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
        lines.append(f"--- Пример {idx} | sim={ex.get('_similarity', 0):.3f} | score={ex.get('_final_score', 0):.3f} ---")
        lines.append("Name,Status,Step,Expected Result")
        for tc in (ex.get('test_cases') or [])[:max_cases_per_example]:
            if total_cases_added >= max_total_cases:
                break
            name = str(tc.get('Name', '')).replace('\n', ' ').strip()
            status = str(tc.get('Status', 'Approved')).replace('\n', ' ').strip() or 'Approved'
            step = str(tc.get('Step', '')).replace('\n', ' ').strip()
            expected = str(tc.get('Expected Result', '')).replace('\n', ' ').strip()

            # Тримминг полей, чтобы промт не перегружал gateway
            if len(step) > max_step_len:
                step = step[:max_step_len].rstrip() + "..."
            if len(expected) > max_expected_len:
                expected = expected[:max_expected_len].rstrip() + "..."

            lines.append(f"{name},{status},{step},{expected}")
            total_cases_added += 1
    lines.append("=== END SMART EXAMPLES ===")
    return "\n".join(lines)


def build_anti_examples_block(project_id, query_text, max_items=5):
    anti_examples = load_anti_examples()
    project_id = (project_id or 'default').strip() or 'default'

    candidates = []
    for anti in anti_examples:
        if anti.get('project_id', 'default') != project_id:
            continue
        base = f"{anti.get('prompt', '')} {anti.get('requirements', '')} {anti.get('feedback', '')}"
        sim = cosine_similarity_counts(
            Counter(tokenize_for_similarity(query_text)),
            Counter(tokenize_for_similarity(base))
        )
        row = dict(anti)
        row['_similarity'] = sim
        candidates.append(row)

    candidates.sort(key=lambda x: x.get('_similarity', 0), reverse=True)
    top = candidates[:max_items]

    if not top:
        return "", []

    error_patterns = []
    for anti in top:
        fb = str(anti.get('feedback', '')).strip()
        if fb:
            error_patterns.append(fb)
        for issue in anti.get('detected_issues', [])[:2]:
            if issue:
                error_patterns.append(str(issue))

    # Дедуп по нижнему регистру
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
    distribution = project_context.get('priority_distribution', {})
    distribution_text = ", ".join([f"{k}:{v}%" for k, v in distribution.items()]) if distribution else "N/A"
    technologies = ", ".join(project_context.get('technologies', []) or ['N/A'])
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
    few_shot_mode='normal'
):
    """Обертка над core.prompt_builder.build_smart_prompt_engine."""
    return build_smart_prompt_engine_core(
        base_prompt=base_prompt,
        requirements_text=requirements_text,
        templates_text=templates_text,
        project_id=project_id,
        few_shot_mode=few_shot_mode,
        load_learning_examples_func=load_learning_examples,
        load_anti_examples_func=load_anti_examples,
        load_project_contexts_func=load_project_contexts,
        save_project_contexts_func=save_project_contexts,
    )

def load_learning_examples():
    """Загрузка примеров для обучения (few-shot learning)"""
    try:
        if os.path.exists(LEARNING_EXAMPLES_FILE):
            with open(LEARNING_EXAMPLES_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        return []
    except Exception as e:
        print(f"Ошибка при загрузке примеров обучения: {e}")
        return []

def save_learning_examples(examples):
    """Сохранение примеров для обучения с умной фильтрацией"""
    try:
        # Ограничиваем количество примеров (храним до 30 лучших)
        if len(examples) > 30:
            # Сортируем по комбинированному рейтингу (рейтинг + успешность)
            examples = sorted(
                examples, 
                key=lambda x: (
                    x.get('rating', 0) * 0.6 + 
                    x.get('success_rate', 0) * 10 * 0.4 +
                    (x.get('test_cases_count', 0) / 100) * 0.1  # Бонус за большее количество тест-кейсов
                ), 
                reverse=True
            )[:30]
            print(f"Отфильтровано до 30 лучших примеров из {len(examples)}")
        
        with open(LEARNING_EXAMPLES_FILE, 'w', encoding='utf-8') as f:
            json.dump(examples, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Ошибка при сохранении примеров обучения: {e}")

def add_learning_example(prompt, requirements_text, templates_text, test_cases, rating=5, success_rate=1.0, project_id='default', user_comment=''):
    """Добавление нового примера для обучения с автоматической оценкой качества"""
    try:
        examples = load_learning_examples()
        
        # Вычисляем качество на основе количества успешно распарсенных тест-кейсов
        if not test_cases:
            success_rate = 0.0
        else:
            error_count = sum(1 for tc in test_cases if tc.get('Status') == 'Error')
            success_rate = 1.0 - (error_count / len(test_cases)) if test_cases else 0.0
        
        # Автоматически корректируем рейтинг на основе успешности
        if success_rate >= 0.9:
            auto_rating = 10  # Отличный результат
        elif success_rate >= 0.7:
            auto_rating = 8   # Хороший результат
        elif success_rate >= 0.5:
            auto_rating = 5   # Средний результат
        else:
            auto_rating = 3   # Плохой результат
        
        # Используем максимальный рейтинг (ручной или автоматический)
        final_rating = max(rating, auto_rating)
        
        # Сохраняем больше тест-кейсов для лучшего обучения (до 500)
        saved_test_cases = test_cases[:50] if test_cases else []
        
        # Создаем новый пример
        new_example = {
            "id": len(examples) + 1,
            "project_id": (project_id or 'default').strip() or 'default',
            "prompt": prompt[:500] if prompt else "",  # Сохраняем начало промпта
            "requirements": requirements_text[:2000] if requirements_text else "",  # Увеличиваем размер
            "templates": templates_text[:2000] if templates_text else "",
            "test_cases": saved_test_cases,  # Сохраняем больше тест-кейсов
            "rating": final_rating,
            "success_rate": success_rate,
            "usage_count": 0,
            "user_comment": (user_comment or '')[:500],
            "test_cases_count": len(test_cases) if test_cases else 0,
            "timestamp": pd.Timestamp.now().isoformat()
        }
        
        examples.append(new_example)
        save_learning_examples(examples)
        print(f"Добавлен новый пример обучения (ID: {new_example['id']}, рейтинг: {final_rating}, успешность: {success_rate:.2%})")
    except Exception as e:
        print(f"Ошибка при добавлении примера обучения: {e}")

def get_few_shot_examples(count=3, max_test_cases_per_example=10):
    """Получение лучших примеров для few-shot learning с полными CSV примерами"""
    try:
        examples = load_learning_examples()
        if not examples:
            return ""
        
        # Обрабатываем старые примеры без поля success_rate
        for ex in examples:
            if 'success_rate' not in ex:
                # Для старых примеров вычисляем успешность на основе наличия тест-кейсов
                if ex.get('test_cases') and len(ex.get('test_cases', [])) > 0:
                    ex['success_rate'] = 0.8  # Предполагаем хорошую успешность для старых примеров
                else:
                    ex['success_rate'] = 0.0
        
        # Фильтруем только успешные примеры (успешность >= 0.7 и рейтинг >= 5)
        successful_examples = [
            ex for ex in examples 
            if ex.get('success_rate', 0) >= 0.7 and ex.get('rating', 0) >= 5 and ex.get('test_cases')
        ]
        
        if not successful_examples:
            # Если нет успешных, берем просто лучшие по рейтингу
            successful_examples = sorted(examples, key=lambda x: x.get('rating', 0), reverse=True)[:count]
        
        # Сортируем по рейтингу и успешности
        sorted_examples = sorted(
            successful_examples, 
            key=lambda x: (x.get('rating', 0) * 0.6 + x.get('success_rate', 0) * 10 * 0.4), 
            reverse=True
        )
        selected = sorted_examples[:count]
        
        if not selected:
            return ""
        
        # Формируем текст с полными CSV примерами
        examples_text = "\n\n=== ПРИМЕРЫ УСПЕШНЫХ ТЕСТ-КЕЙСОВ (для обучения) ===\n\n"
        examples_text += "ВАЖНО: Используй эти примеры как ТОЧНЫЙ образец формата. Генерируй ответ ТОЧНО в таком же формате CSV.\n\n"
        
        for idx, example in enumerate(selected, 1):
            success_rate = example.get('success_rate', 0)
            success_percent = int(success_rate * 100) if isinstance(success_rate, (int, float)) else 0
            examples_text += f"--- Пример {idx} (Рейтинг: {example.get('rating', 0)}, Успешность: {success_percent}%) ---\n"
            
            # Показываем краткое описание промпта
            prompt_preview = example.get('prompt', '')[:150]
            if prompt_preview:
                examples_text += f"Промт: {prompt_preview}...\n\n"
            
            # Показываем полные CSV примеры
            if example.get('test_cases'):
                examples_text += "Правильный формат ответа (CSV):\n"
                examples_text += "Name,Status,Step,Expected Result\n"
                
                # Показываем до max_test_cases_per_example тест-кейсов
                test_cases_to_show = example['test_cases'][:max_test_cases_per_example]
                
                for tc in test_cases_to_show:
                    name = str(tc.get('Name', '')).replace(',', ';').replace('\n', ' ')
                    status = str(tc.get('Status', 'Approved')).replace(',', ';').replace('\n', ' ')
                    step = str(tc.get('Step', '')).replace(',', ';').replace('\n', ' ')
                    expected = str(tc.get('Expected Result', '')).replace(',', ';').replace('\n', ' ')
                    
                    # Экранируем кавычки для CSV
                    if '"' in name or '"' in step or '"' in expected:
                        name = '"' + name.replace('"', '""') + '"'
                        step = '"' + step.replace('"', '""') + '"'
                        expected = '"' + expected.replace('"', '""') + '"'
                    
                    examples_text += f"{name},{status},{step},{expected}\n"
                
                if len(example['test_cases']) > max_test_cases_per_example:
                    examples_text += f"... (и еще {len(example['test_cases']) - max_test_cases_per_example} тест-кейсов)\n"
            
            examples_text += "\n"
        
        examples_text += "=== КОНЕЦ ПРИМЕРОВ ===\n\n"
        examples_text += "КРИТИЧЕСКИ ВАЖНО: Твой ответ ДОЛЖЕН быть ТОЧНО в таком же формате CSV, как в примерах выше. "
        examples_text += "Начинай сразу с заголовка 'Name,Status,Step,Expected Result', без каких-либо объяснений или приветствий.\n\n"
        
        return examples_text
    except Exception as e:
        print(f"Ошибка при получении примеров: {e}")
        import traceback
        traceback.print_exc()
        return ""


def detect_result_issues(test_cases):
    """Выявляет типичные проблемы в неудачном результате."""
    issues = []
    if not test_cases:
        return ["Пустой список тест-кейсов"]

    names = [str(tc.get('Name', '')).strip().lower() for tc in test_cases if tc.get('Name')]
    duplicate_count = len(names) - len(set(names))
    if duplicate_count > 0:
        issues.append(f"Обнаружены дубли названий тест-кейсов: {duplicate_count}")

    empty_expected = sum(1 for tc in test_cases if not str(tc.get('Expected Result', '')).strip())
    if empty_expected > 0:
        issues.append(f"Пустой Expected Result в {empty_expected} кейсах")

    short_steps = sum(1 for tc in test_cases if len(str(tc.get('Step', '')).strip()) < 10)
    if short_steps > 0:
        issues.append(f"Слишком короткие шаги в {short_steps} кейсах")

    error_status = sum(1 for tc in test_cases if str(tc.get('Status', '')).lower() == 'error')
    if error_status > 0:
        issues.append(f"Статус Error в {error_status} кейсах")

    return issues or ["Результат отклонен пользователем без явных структурных ошибок"]


def add_feedback_item(token, project_id, prompt, feedback_type, comment="", rating=None, meta=None):
    items = load_feedback()
    items.append({
        "id": len(items) + 1,
        "token": token,
        "project_id": (project_id or 'default').strip() or 'default',
        "prompt_preview": (prompt or "")[:600],
        "type": feedback_type,  # ok | not_ok | comment
        "comment": (comment or "")[:1000],
        "rating": rating,
        "meta": meta or {},
        "timestamp": pd.Timestamp.now().isoformat(),
    })
    # Ограничиваем хвост фидбека, чтобы файл не рос бесконечно
    if len(items) > 2000:
        items = items[-2000:]
    save_feedback(items)


def add_anti_example(project_id, prompt, requirements_text, templates_text, test_cases, feedback_comment, quality_score=None):
    anti = load_anti_examples()
    detected = detect_result_issues(test_cases)
    anti.append({
        "id": len(anti) + 1,
        "project_id": (project_id or 'default').strip() or 'default',
        "prompt": (prompt or "")[:700],
        "requirements": (requirements_text or "")[:2000],
        "templates": (templates_text or "")[:2000],
        "feedback": (feedback_comment or "")[:1000],
        "detected_issues": detected,
        "quality_score": quality_score,
        "test_cases_count": len(test_cases or []),
        "timestamp": pd.Timestamp.now().isoformat(),
    })
    if len(anti) > 1000:
        anti = anti[-1000:]
    save_anti_examples(anti)


def deduplicate_examples(examples):
    """Удаляет дубликаты примеров по нормализованному ключу."""
    seen = {}
    for ex in examples:
        key = re.sub(r'\s+', ' ', f"{ex.get('project_id', 'default')}::{ex.get('prompt', '')[:250]}").strip().lower()
        current_score = weighted_example_score(ex)
        if key not in seen:
            seen[key] = ex
        else:
            old = seen[key]
            if current_score > weighted_example_score(old):
                seen[key] = ex
    return list(seen.values())


def run_continual_learning_cycle(trigger='manual'):
    """Периодический цикл: анализ качества, чистка, дедуп, отчет."""
    examples = load_learning_examples()
    anti_examples = load_anti_examples()

    before_examples = len(examples)
    before_anti = len(anti_examples)

    # Удаляем слабые и устаревшие примеры
    filtered = []
    removed_low_quality = 0
    removed_old = 0
    for ex in examples:
        succ = float(ex.get('success_rate', 0))
        days = age_days(ex.get('timestamp'))
        usage = int(ex.get('usage_count', 0))
        if succ < 0.4 and usage == 0:
            removed_low_quality += 1
            continue
        if days > 180 and usage < 2:
            removed_old += 1
            continue
        filtered.append(ex)

    deduped = deduplicate_examples(filtered)
    dedup_removed = len(filtered) - len(deduped)

    # Ограничиваем anti examples хвостом
    anti_examples = anti_examples[-1000:]

    save_learning_examples(deduped)
    save_anti_examples(anti_examples)

    avg_quality = 0.0
    if deduped:
        avg_quality = sum(float(x.get('success_rate', 0)) for x in deduped) / len(deduped)

    # Определяем "слабые зоны" по ключевым словам
    category_counts = {"BDD": 0, "API": 0, "Security": 0, "Traditional": 0}
    for ex in deduped:
        style = detect_project_style(ex.get('prompt', ''), ex.get('requirements', ''))
        category_counts[style] = category_counts.get(style, 0) + 1

    recommendations = []
    if category_counts.get("Security", 0) < 5:
        recommendations.append("Мало Security-кейсов. Добавьте промт с фокусом на уязвимости и негативные сценарии.")
    if avg_quality < 0.75:
        recommendations.append("Среднее качество обучающих примеров низкое. Усильте quality-check и ручную валидацию.")
    if not recommendations:
        recommendations.append("База обучающих данных в хорошем состоянии.")

    report = {
        "timestamp": pd.Timestamp.now().isoformat(),
        "trigger": trigger,
        "before_examples": before_examples,
        "after_examples": len(deduped),
        "before_anti_examples": before_anti,
        "after_anti_examples": len(anti_examples),
        "removed_low_quality": removed_low_quality,
        "removed_old": removed_old,
        "removed_duplicates": dedup_removed,
        "average_success_rate": round(avg_quality, 4),
        "category_counts": category_counts,
        "recommendations": recommendations,
        "quality_score_10": round(min(max(avg_quality * 10, 0), 10), 2),
    }
    save_learning_report(report)
    return report

@app.route('/')
def index():
    # Для удобства UX и автотестов: на корне показываем вход.
    return redirect('/login')


@app.route('/process-ui', methods=['GET'])
def process_ui():
    prompts = load_prompts()
    return render_template('index.html', prompts=prompts, active_tab='test_cases')


@app.route('/requirements-assessment', methods=['GET'])
def requirements_assessment_page():
    return render_template('requirements_assessment.html', active_tab='requirements_assessment')

@app.route('/logs-analysis', methods=['GET'])
def logs_analysis_page():
    return render_template('logs_analysis.html', active_tab='logs_analysis')

@app.route('/requirements-assessment/parse-document', methods=['POST'])
def requirements_assessment_parse_document():
    """Извлечение текста из загруженного документа требований."""
    run_id = uuid.uuid4().hex[:12]
    saved_path = None
    created_paths = []
    try:
        file = request.files.get('file')
        if not file or not file.filename:
            return api_error_response("FILE_NOT_SELECTED", "Файл не выбран", status_code=400, run_id=run_id)

        if not is_supported_document(file.filename):
            return api_error_response(
                "UNSUPPORTED_FORMAT",
                "Поддерживаются форматы: PDF, DOCX, DOC, Markdown, TXT",
                status_code=400,
                run_id=run_id,
            )

        saved_path = _save_upload_temporarily(file, "ra_parse", run_id)

        text, source_format, created_paths = extract_document_text(
            saved_path,
            clean_text_func=clean_text_for_api,
        )

        if not str(text or "").strip():
            return api_error_response(
                "EMPTY_DOCUMENT",
                "Не удалось извлечь текст из документа",
                status_code=400,
                run_id=run_id,
            )

        return jsonify({
            "success": True,
            "run_id": run_id,
            "text": text,
            "source_format": source_format,
            "char_count": len(text),
        })
    except ValueError as e:
        return api_error_response("PARSE_DOCUMENT_ERROR", str(e), status_code=400, run_id=run_id)
    except RuntimeError as e:
        return api_error_response("PARSE_DOCUMENT_ERROR", str(e), status_code=400, run_id=run_id)
    except Exception as e:
        return api_error_response("PARSE_DOCUMENT_ERROR", str(e), status_code=500, run_id=run_id)
    finally:
        for path in [saved_path, *created_paths]:
            _delete_temp_file(path)


@app.route('/requirements-assessment/analyze', methods=['POST'])
def requirements_assessment_analyze():
    """Анализ требований через Leopold API."""
    run_id = uuid.uuid4().hex[:12]
    try:
        payload = request.get_json(silent=True) or {}
        document_text = str(payload.get("document_text", "")).strip()
        language = str(payload.get("language", "auto") or "auto").strip().lower()
        task_name = resolve_task_name(
            payload.get("task_name"),
            payload.get("source_filename") or payload.get("requirements_filename"),
        )

        if not document_text:
            return api_error_response(
                "VALIDATION_ERROR",
                "Текст документа обязателен",
                status_code=400,
                run_id=run_id,
            )

        if language not in ("auto", "ru", "en"):
            language = "auto"

        raw_response = call_leopold_assessment_api(document_text, language=language)
        analysis = parse_assessment_response(raw_response)

        token = str(uuid.uuid4())
        pending_path = os.path.join(RA_PENDING_FOLDER, f"{token}.json")
        created_at = pd.Timestamp.now().isoformat()
        with open(pending_path, "w", encoding="utf-8") as f:
            json.dump({
                "token": token,
                "run_id": run_id,
                "task_name": task_name,
                "document_text": document_text,
                "language": language,
                "analysis": analysis,
                "analysis_raw": raw_response,
                "created_at": created_at,
                "confirmed": False,
            }, f, ensure_ascii=False, indent=2)

        return jsonify({
            "success": True,
            "run_id": run_id,
            "token": token,
            "task_name": task_name,
            "download_filename_txt": build_assessment_download_filename(task_name, "txt"),
            "analysis": analysis,
            "preview_html": _render_assessment_preview_html(analysis),
            "preview_text": generate_text_report(
                analysis,
                metadata={"run_id": run_id, "language": language},
            ).decode("utf-8"),
        })
    except ValueError as e:
        return api_error_response("CONFIG_ERROR", str(e), status_code=400, run_id=run_id)
    except Exception as e:
        return api_error_response("ASSESSMENT_ERROR", str(e), status_code=500, run_id=run_id)


def _resolve_assessment_analysis(payload):
    """Пересобирает analysis из сырого ответа Leopold (наиболее полный источник)."""
    raw = payload.get("analysis_raw")
    if raw:
        return parse_assessment_response(raw)
    analysis = payload.get("analysis")
    if analysis:
        return parse_assessment_response(analysis)
    return {}


@app.route('/requirements-assessment/confirm/<token>', methods=['POST'])
def requirements_assessment_confirm(token):
    """Подтверждение результата анализа с возможной ручной правкой."""
    try:
        pending_path = os.path.join(RA_PENDING_FOLDER, f"{token}.json")
        if not os.path.exists(pending_path):
            return api_error_response("RESULT_NOT_FOUND", "Результат не найден или уже обработан", status_code=404)

        body = request.get_json(silent=True) or {}
        with open(pending_path, "r", encoding="utf-8") as f:
            payload = json.load(f)

        payload["analysis"] = _resolve_assessment_analysis(payload)

        metadata = {
            "run_id": payload.get("run_id"),
            "created_at": payload.get("created_at"),
            "language": payload.get("language"),
        }
        payload["text_report"] = generate_text_report(
            payload["analysis"],
            metadata=metadata,
        ).decode("utf-8")

        if body.get("text_report"):
            payload["text_report"] = str(body.get("text_report") or "")

        payload["confirmed"] = True
        payload["confirmed_at"] = pd.Timestamp.now().isoformat()

        with open(pending_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

        return jsonify({"success": True, "token": token})
    except Exception as e:
        return api_error_response("CONFIRM_ASSESSMENT_ERROR", str(e), status_code=500)


@app.route('/requirements-assessment/reject/<token>', methods=['POST'])
def requirements_assessment_reject(token):
    """Отклонение результата анализа без выгрузки."""
    try:
        pending_path = os.path.join(RA_PENDING_FOLDER, f"{token}.json")
        if os.path.exists(pending_path):
            os.remove(pending_path)
        return jsonify({"success": True})
    except Exception as e:
        return api_error_response("REJECT_ASSESSMENT_ERROR", str(e), status_code=500)


@app.route('/api/analyze-logs', methods=['POST'])
def api_analyze_logs():
    """
    Endpoint для анализа логов и ошибок через API ИИ агента.

    Входные данные (JSON):
        log (str): Текст лога или описание ошибки.
        history (list[dict], optional): История предыдущих запросов (для контекста).

    Выходные данные (JSON):
        success (bool): Успешность запроса.
        message (str): Текст для UI.
        analysis (dict): Результат анализа от ИИ (если success=True).

    Статус-коды:
        200 OK: Анализ выполнен.
        400 Bad Request: Невалидные данные.
        429 Too Many Requests: Достигнут лимит запросов.
        500 Internal Server Error: Ошибка API или сервера.
        503 Service Unavailable: Конфигурация LEOPOLD_TOKEN/URL не задана.
    """
    # 1. Валидация входных данных
    try:
        data = request.get_json(force=True)
        if not isinstance(data, dict):
            raise ValueError("JSON должен быть объектом")
    except Exception:
        return jsonify({
            "success": False,
            "message": "Неверный JSON или отсутствует тело запроса",
            "analysis": None
        }), 400

    log_text = data.get('log')
    if not log_text or not isinstance(log_text, str) or not log_text.strip():
        return jsonify({
            "success": False,
            "message": "Поле 'log' должно быть непустой строкой",
            "analysis": None
        }), 400

    # 2. Проверка конфигурации (для единообразия с /requirements-assessment/analyze)
    try:
        require_leopold_token()
    except RuntimeError as e:
        return jsonify({
            "success": False,
            "message": f"Ошибка конфигурации: {str(e)}",
            "analysis": None
        }), 503

    # 3. Анализ (вызов изолированного клиента)
    try:
        result = analyze_log(log_text)
    except Exception as e:
        # Логирование только в debug (без secret-инфо)
        app.logger.error(f"Ошибка анализа лога: {str(e)}", exc_info=True)
        return jsonify({
            "success": False,
            "message": "Неожиданная ошибка анализа",
            "analysis": None
        }), 500

    # 4. Формирование ответа
    if not result.get("success", False):
        return jsonify(result), 429 if "лимит" in result.get("message", "").lower() else 500

    # 5. Логирование (только метаданные — без токенов!)
    app.logger.info(f"Анализ лога завершён. Размер: {len(log_text)} символов.")

    return jsonify(result), 200
@app.route('/requirements-assessment/download/<token>', methods=['GET'])
def requirements_assessment_download(token):
    """Выгрузка отчёта предоценки в TXT, DOCX или PDF."""
    try:
        report_format = (request.args.get("format") or "txt").strip().lower()
        pending_path = os.path.join(RA_PENDING_FOLDER, f"{token}.json")
        if not os.path.exists(pending_path):
            return api_error_response("RESULT_NOT_FOUND", "Результат не найден", status_code=404)

        with open(pending_path, "r", encoding="utf-8") as f:
            payload = json.load(f)

        analysis = _resolve_assessment_analysis(payload)
        task_name = resolve_task_name(
            payload.get("task_name"),
            payload.get("source_filename") or payload.get("requirements_filename"),
        )
        metadata = {
            "run_id": payload.get("run_id"),
            "created_at": payload.get("created_at"),
            "confirmed_at": payload.get("confirmed_at"),
            "language": payload.get("language"),
        }

        if report_format in ("txt", "text"):
            data = generate_text_report(analysis, metadata=metadata)
            return send_file(
                BytesIO(data),
                mimetype="text/plain; charset=utf-8",
                as_attachment=True,
                download_name=build_assessment_download_filename(task_name, "txt"),
            )

        if report_format == "json":
            data = generate_json_report(analysis, metadata=metadata)
            return send_file(
                BytesIO(data),
                mimetype="application/json",
                as_attachment=True,
                download_name=build_assessment_download_filename(task_name, "json"),
            )

        if report_format == "docx":
            data = generate_docx_report(analysis, metadata=metadata)
            return send_file(
                BytesIO(data),
                mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                as_attachment=True,
                download_name=build_assessment_download_filename(task_name, "docx"),
            )

        if report_format == "pdf":
            data = generate_pdf_report(analysis, metadata=metadata)
            return send_file(
                BytesIO(data),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=build_assessment_download_filename(task_name, "pdf"),
            )

        return api_error_response(
            "VALIDATION_ERROR",
            "Неподдерживаемый format. Допустимо: txt, docx, pdf, json",
            status_code=400,
        )
    except RuntimeError as e:
        return api_error_response("DOWNLOAD_ASSESSMENT_ERROR", str(e), status_code=500)
    except Exception as e:
        return api_error_response("DOWNLOAD_ASSESSMENT_ERROR", str(e), status_code=500)


def _render_assessment_preview_html(analysis):
    """Формирует HTML-предпросмотр структурированного анализа."""
    if not isinstance(analysis, dict):
        return "<p>Пустой результат анализа.</p>"

    parts = []
    summary = analysis.get("summary")
    if summary:
        parts.append(f"<section><h3>Краткий итог</h3><p>{_escape_html(summary)}</p></section>")

    lang = analysis.get("language_detected")
    if lang:
        parts.append(f"<p><strong>Язык документа:</strong> {_escape_html(lang)}</p>")

    issues = analysis.get("issues") or {}
    for key, title in ISSUE_SECTION_TITLES.items():
        items = issues.get(key) or []
        if not items:
            continue
        rows = "".join(
            f"<li>{_escape_html(i.get('text', ''))}"
            f"{('<br><em>Рекомендация: ' + _escape_html(i.get('recommendation')) + '</em>') if i.get('recommendation') else ''}"
            f"</li>"
            for i in items
        )
        parts.append(f"<section><h3>{title}</h3><ul>{rows}</ul></section>")

    classification = analysis.get("classification") or {}
    for key, title in CLASSIFICATION_SECTION_TITLES.items():
        items = classification.get(key) or []
        if not items:
            continue
        rows = "".join(
            f"<li>{_escape_html(i.get('description', ''))}</li>"
            for i in items
        )
        parts.append(f"<section><h3>{title}</h3><ul>{rows}</ul></section>")

    time_est = analysis.get("time_estimate") or {}
    if time_est:
        breakdown = time_est.get("breakdown") or []
        fallback_note = ""
        if time_est.get("is_fallback"):
            fallback_note = (
                "<p><em>Оценка рассчитана автоматически "
                "(нейросеть не заполнила детализацию).</em></p>"
            )

        base_days = time_est.get("base_days", time_est.get("total_days", 0))
        buffer_days = time_est.get("buffer_days")
        if buffer_days is None:
            buffer_days = max(
                float(time_est.get("total_with_buffer_days", 0)) - float(base_days or 0),
                0,
            )
        try:
            base_days = round(float(base_days), 1)
            buffer_days = round(float(buffer_days), 1)
            total_days = round(float(time_est.get("total_with_buffer_days", 0)), 1)
        except (TypeError, ValueError):
            total_days = time_est.get("total_with_buffer_days", 0)

        table_html = ""
        if breakdown:
            rows_html = "".join(
                f"<tr><td>{_escape_html(r.get('area', '—'))}</td>"
                f"<td>{r.get('days', 0)}</td>"
                f"<td>{_escape_html(r.get('complexity', '—'))}</td>"
                f"<td>{_escape_html(r.get('notes', ''))}</td></tr>"
                for r in breakdown
            )
            table_html = (
                '<table border="1" cellpadding="6" cellspacing="0" '
                'style="border-collapse:collapse;width:100%">'
                "<thead><tr><th>Область</th><th>Дней</th><th>Сложность</th>"
                "<th>Примечания</th></tr></thead>"
                f"<tbody>{rows_html}</tbody></table>"
            )

        parts.append(
            "<section><h3>Оценка времени тестирования</h3>"
            f"<p>Основное время: <strong>{base_days}</strong> дн.<br>"
            f"Запас ({time_est.get('buffer_percent', 30)}%): <strong>{buffer_days}</strong> дн.<br>"
            f"Итого: <strong>{total_days}</strong> дн.</p>"
            f"{fallback_note}"
            f"{table_html}"
            "</section>"
        )

    if analysis.get("parse_error") and analysis.get("raw_response"):
        parts.append(
            f"<section><h3>Сырой ответ</h3><pre>{_escape_html(analysis.get('raw_response'))}</pre></section>"
        )

    return "".join(parts) if parts else "<p>Структурированный анализ пуст.</p>"


def _escape_html(value):
    text = str(value or "")
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


@app.route('/login', methods=['GET'])
def login_page():
    return render_template('login.html')


@app.route('/register', methods=['GET'])
def register_page():
    return render_template('register.html')


@app.route('/api/register', methods=['POST'])
def api_register_user():
    """Прокси-эндпоинт регистрации.

    Если задана переменная окружения REGISTRATION_SERVICE_URL — проксирует запрос в микросервис.
    Иначе возвращает мок-успех (для MVP/локального тестирования).
    """
    run_id = uuid.uuid4().hex[:12]
    try:
        payload = request.get_json(silent=True) or {}
        email = str(payload.get('email', '')).strip()
        password = str(payload.get('password', '')).strip()
        first_name = str(payload.get('firstName', '')).strip()
        last_name = str(payload.get('lastName', '')).strip()

        if not email:
            return api_error_response("VALIDATION_ERROR", "Email обязателен", status_code=400, run_id=run_id)
        if not password:
            return api_error_response("VALIDATION_ERROR", "Пароль обязателен", status_code=400, run_id=run_id)

        service_url = os.getenv('REGISTRATION_SERVICE_URL', '').strip()
        if service_url:
            try:
                resp = requests.post(
                    service_url,
                    json={
                        "email": email,
                        "password": password,
                        "firstName": first_name,
                        "lastName": last_name,
                    },
                    timeout=12,
                )
            except requests.RequestException as e:
                return api_error_response(
                    "REG_SERVICE_UNAVAILABLE",
                    f"Сервис регистрации недоступен: {e}",
                    status_code=502,
                    run_id=run_id,
                )

            # Пытаемся аккуратно отдать JSON как есть
            try:
                data = resp.json()
            except Exception:
                data = {"success": False, "message": resp.text}

            return jsonify(data), resp.status_code

        # Мок-ответ: имитируем успешную регистрацию
        return jsonify({
            "success": True,
            "message": "Пользователь успешно зарегистрирован",
            "user": {
                "email": email,
                "firstName": first_name,
                "lastName": last_name,
            },
            "run_id": run_id,
        }), 200
    except Exception as e:
        return api_error_response("REGISTER_INTERNAL_ERROR", str(e), status_code=500, run_id=run_id)


@app.route('/health', methods=['GET'])
def healthcheck():
    """Проверка здоровья сервиса для Docker/K8s"""
    doc_reader = legacy_doc_reader_status()
    leopold = leopold_config_status()
    payload = {
        "status": "ok",
        "doc_reader": doc_reader,
        "leopold": {
            "api_url": leopold["api_url"],
            "token_configured": leopold["token_configured"],
            "env_file_exists": leopold["env_file_exists"],
            "env_file": leopold["env_file"],
            "config_source": leopold["config_source"],
            "token_in_file_length": leopold["token_in_file_length"],
            "env_file_encoding": leopold["env_file_encoding"],
        },
    }
    if not doc_reader.get("available"):
        payload["warnings"] = [
            "Пакет sharepoint-to-text не установлен — загрузка .doc недоступна. "
            "Выполните: pip install -r requirements.txt"
        ]
    if not leopold["token_configured"]:
        payload.setdefault("warnings", []).append(
            "LEOPOLD_TOKEN не задан — запросы к Leopold вернут ошибку. "
            f"Укажите токен в {leopold['env_file']} (строка LEOPOLD_TOKEN=...)."
        )
    return jsonify(payload), 200

@app.route('/process', methods=['POST'])
def process_documents():
    requirements_file_path = None
    templates_file_path = None
    created_paths = []
    run_id = uuid.uuid4().hex[:12]
    debug_run_dir = os.path.join(UPLOAD_FOLDER, 'debug', run_id)
    def log_run(message):
        print(f"[run_id={run_id}] {message}")
    try:
        os.makedirs(debug_run_dir, exist_ok=True)
        # Получение данных из формы
        prompt = request.form.get('prompt', '')
        project_id = (request.form.get('project_id', 'default') or 'default').strip() or 'default'
        
        # Обработка загруженного файла требований
        requirements_file = request.files.get('requirements_file')
        requirements_source_name = ""
        if requirements_file and requirements_file.filename:
            requirements_source_name = requirements_file.filename
        task_name = resolve_task_name(
            request.form.get('task_name'),
            requirements_source_name,
        )
        log_run(f"Начало обработки /process, project_id={project_id}, task_name={task_name}")

        requirements_text = ""
        requirements_tables_meta = []
        if requirements_file and requirements_file.filename:
            requirements_file_path = _save_upload_temporarily(requirements_file, "requirements", run_id)
            log_run(f"Загружен requirements_file: {requirements_file.filename}")
            requirements_text, requirements_tables_meta = extract_text_and_tables_from_word(
                requirements_file_path,
                clean_text_func=clean_text_for_api,
            )
        
        # Обработка шаблонов тестовых сценариев
        templates_file = request.files.get('templates_file')
        templates_text = ""
        if templates_file and templates_file.filename:
            templates_file_path = _save_upload_temporarily(templates_file, "templates", run_id)
            log_run(f"Загружен templates_file: {templates_file.filename}")
            templates_text = extract_text_from_word_document(
                templates_file_path,
                clean_text_func=clean_text_for_api,
            )
        
        # Очищаем промт от специальных символов и абзацев
        cleaned_prompt = clean_text_for_api(prompt) if prompt else ""
        
        # Заменяем плейсхолдеры в промте на реальный текст
        # Варианты фраз для замены текста требований (регистронезависимый поиск)
        requirements_placeholders = [
            '*Тут вставить текстовый формат документа*',
            '*Тут текст требований*',
            '*Тут вставить текст требований*',
            '*Тут вставить документ*',
            '<ТУТ БУДЕТ ВСТАВЛЕН ТЕКСТ ДОКУМЕНТА>',
            '<ТУТ БУДЕТ ВСТАВЛЕН ТЕКСТ ТРЕБОВАНИЙ>',
            '*Тут вставить текстовый формат документа*',
            '*Тут вставить документ*',
            '*тут вставить текстовый формат документа*',
            '*тут текст требований*',
            '*тут вставить текст требований*',
            '*тут вставить документ*'
        ]
        
        # Варианты фраз для замены текста шаблонов (регистронезависимый поиск)
        templates_placeholders = [
            '*Вставить шаблон*',
            '*вставить шаблон*',
            '*Тут вставить шаблон*',
            '*Тут текст шаблонов*',
            '*Тут вставить шаблоны*',
            '*Тут вставить шаблоны сценариев*',
            '*Тут вставить шаблон сценариев*',
            '*Тут вставить шаблон интеграционного сценария*',
            '*Тут вставить шаблон интеграционного сценария"*',
            '*Тут вставить шаблоны*',
            '*тут вставить шаблон*',
            '*тут текст шаблонов*',
            '*тут вставить шаблоны*'
        ]

        def build_chunk_prompt_shell(prompt_text, uploaded_requirements_text):
            """
            Для chunked-режима shell должен содержать только инструкции пользователя.
            Если UI уже вставил полный текст загруженного ТЗ в textarea, удаляем его,
            иначе один и тот же полный документ попадёт в каждый чанк.
            """
            shell_text = str(prompt_text or "")
            req_text = str(uploaded_requirements_text or "").strip()
            if req_text and len(req_text) > chunk_config.SINGLE_MAX:
                if req_text in shell_text:
                    shell_text = shell_text.replace(req_text, "")
                else:
                    # Частый UI-сценарий: инструкция до первой пустой строки, затем тело ТЗ.
                    head, body = split_prompt_shell_and_body(shell_text)
                    body_prose = extract_prose_from_requirements(body) if body else ""
                    if body_prose and len(body_prose) > chunk_config.SINGLE_MAX:
                        shell_text = head

            for ph in requirements_placeholders:
                shell_text = re.sub(re.escape(ph), "", shell_text, flags=re.IGNORECASE)
            shell_text = re.sub(r"\n{3,}", "\n\n", shell_text).strip()
            return clean_text_for_api(shell_text) if shell_text else ""
        
        prose_text = extract_prose_from_requirements(requirements_text)
        # Важно: shell/body делим по исходному prompt до clean_text_for_api(),
        # потому что clean_text_for_api схлопывает переводы строк в пробелы.
        chunk_prompt_shell = build_chunk_prompt_shell(prompt, requirements_text)
        shell, body = split_prompt_shell_and_body(prompt)
        shell = clean_text_for_api(shell) if shell else ""
        body = clean_text_for_api(body) if body else ""
        body_prose = extract_prose_from_requirements(body) if body else ""
        if not body_prose and body:
            body_prose = body

        # Если файл/парсер дал маленькую prose_text, но в textarea уже лежит большой
        # документ, не отправляем весь prompt одним запросом. Такое бывает, когда UI
        # вставил текст требований в prompt, а uploaded requirements_text пустой/малый.
        cleaned_prompt_len = len((cleaned_prompt or "").strip())
        if len(prose_text or "") <= chunk_config.SINGLE_MAX:
            if len(body_prose or "") > chunk_config.SINGLE_MAX:
                prose_text = body_prose
                chunk_prompt_shell = shell
            elif cleaned_prompt_len > chunk_config.SINGLE_MAX:
                prose_text = extract_prose_from_requirements(cleaned_prompt) or cleaned_prompt
                chunk_prompt_shell = ""
            elif not (requirements_text or "").strip() and body_prose:
                prose_text = body_prose
                chunk_prompt_shell = shell

        cleaned_prose_text = clean_prompt_artifacts_from_body(prose_text)
        if cleaned_prose_text != prose_text:
            log_run(
                "Chunk cleanup: удалены prompt-инструкции из prose_text "
                f"({len(prose_text or '')} -> {len(cleaned_prose_text or '')} симв.)"
            )
            prose_text = cleaned_prose_text

        requirement_index = build_requirement_index(
            prose_text=prose_text,
            tables_meta=requirements_tables_meta,
        )
        log_run(f"Requirement index: {len(requirement_index)} элементов")

        log_run(
            "Chunk diagnostics: "
            f"enabled={chunk_config.chunking_enabled()}, "
            f"SINGLE_MAX={chunk_config.SINGLE_MAX}, "
            f"requirements_text={len(requirements_text or '')}, "
            f"prose_text={len(prose_text or '')}, "
            f"cleaned_prompt={cleaned_prompt_len}, "
            f"prompt_body={len(body_prose or '')}, "
            f"shell={len(chunk_prompt_shell or '')}"
        )
        chunk_plan = build_chunk_plan(prose_text)
        log_run(
            f"Chunk plan: mode={chunk_plan.mode}, "
            f"chunks={chunk_plan.chunks_total}, prose_chars={chunk_plan.prose_chars}"
        )
        processing_info = None

        if chunk_plan.mode != "single" and not requirements_text.strip() and prose_text.strip():
            log_run(
                f"Чанкинг prompt-only: проза={chunk_plan.prose_chars} симв., "
                f"shell={len(chunk_prompt_shell or '')} симв., "
                f"фрагментов={chunk_plan.chunks_total}"
            )

        if chunk_plan.mode == "blocked":
            raise ValueError("; ".join(chunk_plan.warnings))

        # Заменяем плейсхолдеры на реальный текст (регистронезависимо)
        final_prompt = cleaned_prompt
        for placeholder in requirements_placeholders:
            # Ищем в разных регистрах
            placeholder_lower = placeholder.lower()
            if placeholder_lower in final_prompt.lower():
                # Находим точное вхождение с учетом регистра
                pattern = re.escape(placeholder)
                # ВАЖНО: replacement может содержать backslash (\W и т.п.) — используем lambda, чтобы re не интерпретировал escape-последовательности
                repl_text = requirements_text if requirements_text else ''
                final_prompt = re.sub(pattern, lambda _m, rt=repl_text: rt, final_prompt, flags=re.IGNORECASE)
        
        for placeholder in templates_placeholders:
            # Ищем в разных регистрах
            placeholder_lower = placeholder.lower()
            if placeholder_lower in final_prompt.lower():
                # Находим точное вхождение с учетом регистра
                pattern = re.escape(placeholder)
                repl_text = templates_text if templates_text else ''
                final_prompt = re.sub(pattern, lambda _m, tt=repl_text: tt, final_prompt, flags=re.IGNORECASE)
        
        # Если плейсхолдеры не найдены, добавляем текст в конец (для обратной совместимости)
        if requirements_text and not any(ph.lower() in cleaned_prompt.lower() for ph in requirements_placeholders):
            final_prompt += f" Требования к системе: {requirements_text}"
        
        if templates_text and not any(ph.lower() in cleaned_prompt.lower() for ph in templates_placeholders):
            final_prompt += f" Шаблоны тестовых сценариев: {templates_text}"
        
        # Главный движок генерации промта (quality / context для ответа UI)
        prompt_engine = build_smart_prompt_engine(
            base_prompt=final_prompt,
            requirements_text=requirements_text,
            templates_text=templates_text,
            project_id=project_id
        )
        full_prompt = prompt_engine.get("full_prompt", final_prompt)
        full_prompt_len = len(full_prompt or "")

        # Последняя защита: режим выбирается по prose_text до финальной сборки prompt-а,
        # но реальные few-shot/context/таблицы могут раздуть full_prompt. В таком случае
        # не отправляем один большой запрос, а используем chunk pipeline даже для 1 фрагмента.
        if (
            chunk_plan.mode == "single"
            and chunk_config.chunking_enabled()
            and full_prompt_len > chunk_config.SINGLE_MAX
        ):
            if not chunk_plan.chunks:
                fallback_prose = (
                    prose_text
                    or body_prose
                    or extract_prose_from_requirements(cleaned_prompt)
                    or cleaned_prompt
                )
                fallback_prose = clean_prompt_artifacts_from_body(fallback_prose)
                if (fallback_prose or "").strip():
                    prose_text = fallback_prose
                    chunk_plan = build_chunk_plan(prose_text)
            if chunk_plan.chunks:
                chunk_plan.mode = "chunked"
                chunk_plan.warnings.append(
                    "Single mode отменён: итоговый prompt больше CHUNK_SINGLE_MAX "
                    f"({full_prompt_len} > {chunk_config.SINGLE_MAX})"
                )
                log_run(
                    "Chunk guard: single mode отменён, "
                    f"full_prompt={full_prompt_len}, SINGLE_MAX={chunk_config.SINGLE_MAX}, "
                    f"prose={chunk_plan.prose_chars}, chunks={chunk_plan.chunks_total}"
                )
                if chunk_plan.chunks_total == 1:
                    log_run(
                        "Chunk guard: проза требований помещается в один фрагмент "
                        f"({chunk_plan.prose_chars} <= {chunk_config.SINGLE_MAX}); "
                        "таблицы обрабатываются отдельно table-driven слоем"
                    )
        
        raw_ai_path = os.path.join(debug_run_dir, 'raw_ai.txt')
        if chunk_plan.mode == "single":
            log_run("Отправка запроса в ИИ (режим single)")
            test_cases = simulate_neural_network_processing(full_prompt, debug_file_path=raw_ai_path)
        else:
            log_run(
                f"Отправка в ИИ по чанкам: mode={chunk_plan.mode}, "
                f"фрагментов={chunk_plan.chunks_total}, проза={chunk_plan.prose_chars} симв."
            )
            test_cases, processing_info = generate_test_cases_chunked(
                chunk_plan,
                cleaned_prompt=chunk_prompt_shell,
                requirements_placeholders=requirements_placeholders,
                templates_placeholders=templates_placeholders,
                templates_text=templates_text,
                project_id=project_id,
                build_smart_prompt_engine=build_smart_prompt_engine,
                simulate_neural_network_processing=simulate_neural_network_processing,
                parse_chunk_timeout=is_gateway_timeout_error,
                debug_run_dir=debug_run_dir,
                log_fn=log_run,
                requirement_index=requirement_index,
            )

        # Копируем request/response Leopold в debug-папку запуска (single — последний глобальный; chunked — manifest)
        try:
            if processing_info and processing_info.get("mode") != "single":
                manifest_path = os.path.join(debug_run_dir, "chunks_manifest.json")
                if os.path.exists(manifest_path):
                    shutil.copy2(manifest_path, os.path.join(debug_run_dir, "request.json"))
                    log_run(
                        "Чанкинг: per-chunk артефакты см. chunks_manifest.json, "
                        "chunk_N_request.json, chunk_N_response.json"
                    )
            else:
                req_src = os.path.join(UPLOAD_FOLDER, 'leopold_api_request.json')
                resp_src = os.path.join(UPLOAD_FOLDER, 'leopold_api_response.json')
                if os.path.exists(req_src):
                    shutil.copy2(req_src, os.path.join(debug_run_dir, 'request.json'))
                if os.path.exists(resp_src):
                    shutil.copy2(resp_src, os.path.join(debug_run_dir, 'response.json'))
        except Exception as e:
            log_run(f"Не удалось скопировать request/response в debug-папку: {e}")
        # Табличные требования: строим стабильные шаги напрямую из таблицы (1 строка таблицы = 1 строка Step в CSV),
        # и убираем дубли из ответа ИИ, если он сгенерировал кейсы по строкам таблицы.
        table_driven_cases = build_table_driven_test_cases(requirements_tables_meta)
        log_run(f"AI test_cases до удаления дублей табличных строк: {len(test_cases or [])}")
        test_cases = remove_ai_table_row_cases(test_cases, requirements_tables_meta)
        log_run(f"AI test_cases после удаления дублей табличных строк: {len(test_cases or [])}")
        log_run(f"Table-driven cases: {len(table_driven_cases or [])}")
        test_cases = table_driven_cases + (test_cases or [])
        test_cases, incomplete_stats = filter_incomplete_test_cases(test_cases, return_stats=True)
        if incomplete_stats.get("incomplete_removed"):
            log_run(
                "Incomplete cases filter: удалено кейсов без Step/Expected Result "
                f"{incomplete_stats.get('incomplete_removed', 0)}"
            )
        log_run(f"Итоговых test_cases перед CSV: {len(test_cases or [])}")

        coverage_report = None
        if chunk_config.coverage_audit_enabled():
            test_cases = annotate_cases_with_requirement_ids(test_cases, requirement_index)
            test_cases, final_dedupe_stats = dedupe_test_cases(test_cases, return_stats=True)
            if final_dedupe_stats.get("exact_removed") or final_dedupe_stats.get("requirement_removed"):
                log_run(
                    "Final dedupe: "
                    f"exact={final_dedupe_stats.get('exact_removed', 0)}, "
                    f"requirement={final_dedupe_stats.get('requirement_removed', 0)}"
                )
            coverage_report = build_coverage_report(requirement_index, test_cases)
            log_run(
                "Coverage audit: "
                f"coverage={coverage_report.get('coverage_pct')}%, "
                f"uncovered={coverage_report.get('uncovered_count')}, "
                f"unanchored={coverage_report.get('unanchored_count')}, "
                f"over_covered={coverage_report.get('over_covered_count')}"
            )
            try:
                with open(os.path.join(debug_run_dir, "coverage_report.json"), "w", encoding="utf-8") as f:
                    json.dump(coverage_report, f, ensure_ascii=False, indent=2)
            except Exception as e:
                log_run(f"Не удалось сохранить coverage_report.json: {e}")

            if chunk_config.coverage_filter_unanchored_enabled():
                mapped = coverage_report.get("case_requirement_map", {})
                before_filter = len(test_cases or [])
                test_cases = [
                    case
                    for idx, case in enumerate(test_cases or [])
                    if mapped.get(str(idx))
                ]
                log_run(
                    f"Coverage filter: удалено unanchored кейсов {before_filter - len(test_cases)}"
                )

        test_cases, name_group_stats = group_test_cases_by_name(test_cases, return_stats=True)
        if name_group_stats.get("merged_cases"):
            log_run(
                "Группировка по Name: "
                f"склеено кейсов={name_group_stats.get('merged_cases', 0)}, "
                f"добавлено шагов={name_group_stats.get('merged_steps', 0)}"
            )

        if processing_info is None:
            processing_info = {
                "mode": chunk_plan.mode,
                "prose_chars": chunk_plan.prose_chars,
                "chunks_total": 1,
                "chunks_ok": 1,
                "chunks_failed": 0,
                "truncated": False,
                "warnings": list(chunk_plan.warnings),
            }
        processing_info["table_driven_cases"] = len(table_driven_cases or [])
        processing_info["total_cases"] = len(test_cases or [])
        processing_info["name_grouping"] = name_group_stats
        if coverage_report:
            processing_info["coverage"] = {
                "requirements_total": coverage_report.get("requirements_total", 0),
                "coverage_pct": coverage_report.get("coverage_pct", 0),
                "uncovered_count": coverage_report.get("uncovered_count", 0),
                "unanchored_count": coverage_report.get("unanchored_count", 0),
                "over_covered_count": coverage_report.get("over_covered_count", 0),
            }
            if 'final_dedupe_stats' in locals():
                processing_info["final_dedupe"] = final_dedupe_stats
                if final_dedupe_stats.get("exact_removed") or final_dedupe_stats.get("requirement_removed"):
                    processing_info.setdefault("warnings", []).append(
                        "Финальная дедупликация: удалено "
                        f"{final_dedupe_stats.get('exact_removed', 0)} точных и "
                        f"{final_dedupe_stats.get('requirement_removed', 0)} requirement-aware дублей."
                    )

        # Генерация CSV файла
        csv_data = generate_csv(test_cases)

        # Сохраняем финальный результат после всех преобразований (табличные шаги, дедуп и т.п.)
        # для отладки/сравнения с тем, что скачивается.
        try:
            processed_csv_path = os.path.join(UPLOAD_FOLDER, 'last_processed_test_cases.csv')
            with open(processed_csv_path, 'wb') as f:
                f.write(csv_data)
            log_run(f"Финальный CSV после обработки сохранен в: {processed_csv_path}")

            # Пер-run копия финального CSV для точной трассировки
            with open(os.path.join(debug_run_dir, 'processed.csv'), 'wb') as f:
                f.write(csv_data)
        except Exception as e:
            log_run(f"Не удалось сохранить last_processed_test_cases.csv: {e}")

        # Сохраняем результат во временное хранилище до подтверждения пользователем
        token = str(uuid.uuid4())
        pending_path = os.path.join(PENDING_FOLDER, f"{token}.json")
        with open(pending_path, 'w', encoding='utf-8') as f:
            json.dump({
                "token": token,
                "run_id": run_id,
                "task_name": task_name,
                "requirements_filename": requirements_source_name,
                "prompt": prompt,
                "project_id": project_id,
                "requirements_text": requirements_text,
                "requirements_tables_meta": requirements_tables_meta,
                "requirement_index": requirement_index,
                "templates_text": templates_text,
                "test_cases": test_cases,
                "coverage_report": coverage_report,
                "quality_score": prompt_engine.get("quality", {}).get("score"),
                "quality_issues": prompt_engine.get("quality", {}).get("issues", []),
                "quality_recommendations": prompt_engine.get("quality", {}).get("recommendations", []),
                "project_context": prompt_engine.get("project_context", {}),
                "selected_examples": [
                    {
                        "id": ex.get("id"),
                        "similarity": ex.get("_similarity"),
                        "weighted_score": ex.get("_final_score")
                    }
                    for ex in prompt_engine.get("selected_examples", [])
                ],
                "anti_patterns": prompt_engine.get("anti_patterns", []),
                "processing": processing_info,
                "created_at": pd.Timestamp.now().isoformat(),
                "confirmed": False
            }, f, ensure_ascii=False, indent=2)

        # Для предпросмотра: первые N строк CSV (без бинарных данных)
        try:
            csv_preview = csv_data.decode('utf-8', errors='ignore')
        except Exception:
            csv_preview = ""

        preview_lines = csv_preview.splitlines()
        # Ограничиваем текстовый предпросмотр CSV (он может быть огромным), но таблица в UI теперь строится из preview_test_cases.
        preview_limit = 200
        preview_text = "\n".join(preview_lines[:preview_limit])

        # Предпросмотр "как в файле": отдаём структурированные строки (колонки) + вспомогательно текст CSV
        preview_test_cases = test_cases or []
        preview_rows_limit = len(preview_test_cases)

        return jsonify({
            "success": True,
            "run_id": run_id,
            "debug_run_dir": debug_run_dir.replace('\\', '/'),
            "token": token,
            "task_name": task_name,
            "download_filename": build_test_cases_download_filename(task_name),
            "preview_test_cases": preview_test_cases,
            "preview_total_count": len(test_cases or []),
            "preview_limit": preview_rows_limit,
            # Оставляем CSV-текст для обратной совместимости/диагностики
            "preview_csv": preview_text,
            "preview_truncated": len(preview_lines) > preview_limit,
            "quality_score": prompt_engine.get("quality", {}).get("score", 0),
            "quality_issues": prompt_engine.get("quality", {}).get("issues", []),
            "recommendations": prompt_engine.get("quality", {}).get("recommendations", []),
            "project_context": prompt_engine.get("project_context", {}),
            "processing": processing_info,
        })
        
    except ValueError as e:
        # Ошибки конфигурации (отсутствие API ключа)
        error_msg = f"Ошибка конфигурации: {str(e)}. Пожалуйста, настройте переменные окружения для API ИИ."
        log_run(error_msg)
        return api_error_response("CONFIG_ERROR", error_msg, status_code=400, run_id=run_id)
    except Exception as e:
        error_msg = f"Произошла ошибка при обработке: {str(e)}"
        log_run(error_msg)  # Вывод ошибки в консоль для отладки
        import traceback
        traceback.print_exc()
        return api_error_response("PROCESS_ERROR", error_msg, status_code=500, run_id=run_id)
    finally:
        # Всегда очищаем загруженные пользователем файлы требований/шаблонов,
        # чтобы в uploads не копились исходники. Не трогаем uploads/pending и логи.
        for p in (requirements_file_path, templates_file_path, *created_paths):
            _delete_temp_file(p, log_fn=log_run)


@app.route('/confirm-result/<token>', methods=['POST'])
def confirm_result(token):
    """Подтверждение результата пользователем: фиксируем для самообучения"""
    try:
        body = request.get_json(silent=True) or {}
        user_rating = body.get("rating", 10)
        user_comment = body.get("comment", "")

        try:
            user_rating = int(user_rating)
        except Exception:
            user_rating = 10
        user_rating = max(1, min(10, user_rating))

        pending_path = os.path.join(PENDING_FOLDER, f"{token}.json")
        if not os.path.exists(pending_path):
            return api_error_response("RESULT_NOT_FOUND", "Результат не найден или уже обработан", status_code=404)

        with open(pending_path, 'r', encoding='utf-8') as f:
            payload = json.load(f)

        if payload.get("confirmed"):
            return jsonify({"success": True})

        test_cases = payload.get("test_cases", [])
        prompt = payload.get("prompt", "")
        project_id = payload.get("project_id", "default")
        requirements_text = payload.get("requirements_text", "")
        templates_text = payload.get("templates_text", "")
        quality_score = payload.get("quality_score")

        # Сохраняем пример для обучения только после подтверждения
        if test_cases and len(test_cases) > 0:
            error_count = sum(1 for tc in test_cases if tc.get('Status') == 'Error')
            success_rate = 1.0 - (error_count / len(test_cases)) if test_cases else 0.0
            add_learning_example(
                prompt,
                requirements_text,
                templates_text,
                test_cases,
                rating=user_rating,
                success_rate=success_rate,
                project_id=project_id,
                user_comment=user_comment
            )

        add_feedback_item(
            token=token,
            project_id=project_id,
            prompt=prompt,
            feedback_type="ok",
            comment=user_comment,
            rating=user_rating,
            meta={"quality_score": quality_score}
        )

        # Увеличиваем usage_count для примеров, выбранных smart selector
        selected_examples = payload.get("selected_examples", [])
        if selected_examples:
            ids = {ex.get("id") for ex in selected_examples if ex.get("id")}
            all_examples = load_learning_examples()
            for ex in all_examples:
                if ex.get("id") in ids:
                    ex["usage_count"] = int(ex.get("usage_count", 0)) + 1
            save_learning_examples(all_examples)

        update_project_context_after_feedback(project_id, test_cases=test_cases, quality_score=quality_score)
        report = run_continual_learning_cycle(trigger='confirm')

        payload["confirmed"] = True
        payload["confirmed_rating"] = user_rating
        payload["confirmed_comment"] = user_comment
        with open(pending_path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

        return jsonify({"success": True, "learning_report": report})
    except Exception as e:
        return api_error_response("CONFIRM_RESULT_ERROR", f"Ошибка подтверждения результата: {str(e)}", status_code=500)


@app.route('/reject-result/<token>', methods=['POST'])
def reject_result(token):
    """Отклонение результата: ничего не сохраняем"""
    try:
        body = request.get_json(silent=True) or {}
        comment = body.get("comment", "")
        rating = body.get("rating")

        pending_path = os.path.join(PENDING_FOLDER, f"{token}.json")
        if os.path.exists(pending_path):
            with open(pending_path, 'r', encoding='utf-8') as f:
                payload = json.load(f)

            add_anti_example(
                project_id=payload.get("project_id", "default"),
                prompt=payload.get("prompt", ""),
                requirements_text=payload.get("requirements_text", ""),
                templates_text=payload.get("templates_text", ""),
                test_cases=payload.get("test_cases", []),
                feedback_comment=comment,
                quality_score=payload.get("quality_score")
            )
            add_feedback_item(
                token=token,
                project_id=payload.get("project_id", "default"),
                prompt=payload.get("prompt", ""),
                feedback_type="not_ok",
                comment=comment,
                rating=rating,
                meta={"quality_score": payload.get("quality_score")}
            )
            os.remove(pending_path)
        report = run_continual_learning_cycle(trigger='reject')
        return jsonify({"success": True, "learning_report": report})
    except Exception as e:
        return api_error_response("REJECT_RESULT_ERROR", f"Ошибка отклонения результата: {str(e)}", status_code=500)


@app.route('/download-result/<token>', methods=['GET'])
def download_result(token):
    """Скачивание CSV по токену (после подтверждения или без него)"""
    try:
        feedback = load_feedback()
        return jsonify({"success": True, "feedback": feedback[-300:]})
    except Exception as e:
        return api_error_response("GET_FEEDBACK_ERROR", f"Ошибка получения feedback: {str(e)}", status_code=500)


@app.route('/save-project-context', methods=['POST'])
def save_project_context_route():
    """Создание/обновление контекста проекта."""
    try:
        data = request.get_json() or {}
        project_id = (data.get('project_id', 'default') or 'default').strip() or 'default'
        contexts = load_project_contexts()
        target = None
        for ctx in contexts:
            if ctx.get('project_id') == project_id:
                target = ctx
                break
        if target is None:
            target = get_or_create_project_context(project_id)
            contexts = load_project_contexts()
            for ctx in contexts:
                if ctx.get('project_id') == project_id:
                    target = ctx
                    break

        if 'preferred_style' in data:
            target['preferred_style'] = str(data.get('preferred_style') or 'Traditional')
        if 'avg_steps' in data:
            try:
                target['avg_steps'] = float(data.get('avg_steps'))
            except Exception:
                pass
        if 'technologies' in data and isinstance(data.get('technologies'), list):
            target['technologies'] = data.get('technologies')
        if 'priority_distribution' in data and isinstance(data.get('priority_distribution'), dict):
            target['priority_distribution'] = data.get('priority_distribution')
        target['last_used'] = pd.Timestamp.now().isoformat()

        save_project_contexts(contexts)
        return jsonify({"success": True, "project_context": target})
    except Exception as e:
        return api_error_response("SAVE_PROJECT_CONTEXT_ERROR", f"Ошибка сохранения контекста проекта: {str(e)}", status_code=500)

@app.route('/save-prompt', methods=['POST'])
def save_prompt():
    """Сохранение нового промта"""
    try:
        data = request.get_json()
        prompt_name = data.get('name', '')
        prompt_content = data.get('content', '')
        
        if not prompt_name or not prompt_content:
            return api_error_response("VALIDATION_ERROR", "Имя и содержание промта обязательны", status_code=400)
        
        # Загружаем существующие промты
        prompts = load_prompts()
        
        # Генерируем новый ID
        new_id = max([p['id'] for p in prompts]) + 1 if prompts else 1
        
        # Добавляем новый промт
        new_prompt = {
            "id": new_id,
            "name": prompt_name,
            "content": prompt_content
        }
        prompts.append(new_prompt)
        
        # Сохраняем обновлённый список промтов
        save_prompts(prompts)
        
        return jsonify({"success": True, "id": new_id})
    except Exception as e:
        return api_error_response("SAVE_PROMPT_ERROR", f"Ошибка при сохранении промта: {str(e)}", status_code=500)

@app.route('/delete-prompt/<int:prompt_id>', methods=['DELETE'])
def delete_prompt(prompt_id):
    """Удаление промта по ID"""
    try:
        # Загружаем существующие промты
        prompts = load_prompts()
        
        # Удаляем промт с указанным ID
        prompts = [p for p in prompts if p['id'] != prompt_id]
        
        # Сохраняем обновлённый список промтов
        save_prompts(prompts)
        
        return jsonify({"success": True})
    except Exception as e:
        return api_error_response("DELETE_PROMPT_ERROR", f"Ошибка при удалении промта: {str(e)}", status_code=500)

@app.route('/get-prompts', methods=['GET'])
def get_prompts():
    """Получение списка всех промтов"""
    try:
        prompts = load_prompts()
        return jsonify({"prompts": prompts})
    except Exception as e:
        return api_error_response("GET_PROMPTS_ERROR", f"Ошибка при получении промтов: {str(e)}", status_code=500)


@app.route('/save-template', methods=['POST'])
def save_template():
    """Сохранение нового шаблона промта"""
    try:
        data = request.get_json()
        template_name = data.get('name', '')
        template_content = data.get('content', '')

        if not template_name or not template_content:
            return api_error_response("VALIDATION_ERROR", "Имя и содержание шаблона обязательны", status_code=400)

        templates = load_templates_library()
        new_id = max([t['id'] for t in templates]) + 1 if templates else 1

        new_template = {
            "id": new_id,
            "name": template_name,
            "content": template_content
        }
        templates.append(new_template)
        save_templates_library(templates)

        return jsonify({"success": True, "id": new_id})
    except Exception as e:
        return api_error_response("SAVE_TEMPLATE_ERROR", f"Ошибка при сохранении шаблона: {str(e)}", status_code=500)


@app.route('/delete-template/<int:template_id>', methods=['DELETE'])
def delete_template(template_id):
    """Удаление шаблона промта по ID"""
    try:
        templates = load_templates_library()
        templates = [t for t in templates if t['id'] != template_id]
        save_templates_library(templates)
        return jsonify({"success": True})
    except Exception as e:
        return api_error_response("DELETE_TEMPLATE_ERROR", f"Ошибка при удалении шаблона: {str(e)}", status_code=500)


@app.route('/get-templates', methods=['GET'])
def get_templates():
    """Получение списка шаблонов промта"""
    try:
        templates = load_templates_library()
        return jsonify({"templates": templates})
    except Exception as e:
        return api_error_response("GET_TEMPLATES_ERROR", f"Ошибка при получении шаблонов: {str(e)}", status_code=500)

@app.route('/save-learning-example', methods=['POST'])
def save_learning_example_route():
    """Сохранение примера для обучения с оценкой"""
    try:
        data = request.get_json()
        prompt = data.get('prompt', '')
        requirements = data.get('requirements', '')
        templates = data.get('templates', '')
        test_cases = data.get('test_cases', [])
        rating = data.get('rating', 5)  # Рейтинг от 1 до 10
        
        if not prompt or not test_cases:
            return api_error_response("VALIDATION_ERROR", "Промт и тест-кейсы обязательны", status_code=400)
        
        add_learning_example(prompt, requirements, templates, test_cases, rating)
        return jsonify({"success": True})
    except Exception as e:
        return api_error_response("SAVE_LEARNING_EXAMPLE_ERROR", f"Ошибка при сохранении примера: {str(e)}", status_code=500)

@app.route('/get-learning-examples', methods=['GET'])
def get_learning_examples_route():
    """Получение списка примеров для обучения"""
    try:
        examples = load_learning_examples()
        # Возвращаем только основные данные (без полного содержимого)
        simplified = []
        for ex in examples:
            simplified.append({
                "id": ex.get('id'),
                "prompt_preview": ex.get('prompt', '')[:100] + '...' if len(ex.get('prompt', '')) > 100 else ex.get('prompt', ''),
                "test_cases_count": len(ex.get('test_cases', [])),
                "rating": ex.get('rating', 0),
                "timestamp": ex.get('timestamp', '')
            })
        return jsonify({"examples": simplified})
    except Exception as e:
        return api_error_response("GET_LEARNING_EXAMPLES_ERROR", f"Ошибка при получении примеров: {str(e)}", status_code=500)

@app.route('/extract-text', methods=['POST'])
def extract_text():
    """Извлечение текста из загруженного файла требований"""
    run_id = uuid.uuid4().hex[:12]
    file_path = None
    try:
        if 'file' not in request.files:
            return api_error_response("FILE_NOT_FOUND", "Файл не найден", status_code=400)
        
        file = request.files['file']
        if file.filename == '':
            return api_error_response("FILE_NOT_SELECTED", "Файл не выбран", status_code=400)
        
        # Сохраняем файл временно
        file_path = _save_upload_temporarily(file, "extract", run_id)

        text = extract_text_from_word_document(
            file_path,
            clean_text_func=clean_text_for_api,
        )

        return jsonify({
            "success": True,
            "text": text,
            "char_count": len(text or ""),
        })
    except Exception as e:
        return api_error_response("EXTRACT_TEXT_ERROR", f"Ошибка при извлечении текста: {str(e)}", status_code=500)
    finally:
        _delete_temp_file(file_path)

def clean_text_for_api(text):
    """Мягкая нормализация текста для API без потери полезной семантики."""
    if not text:
        return ""
    
    try:
        # Преобразуем в строку, если это не строка
        if not isinstance(text, str):
            text = str(text)

        text = sanitize_document_text(text)

        # Сохраняем параграфы: двойные переносы (\n\n) считаем границами разделов.
        # Временный маркер, который гарантированно не встретится в обычном тексте.
        PARAGRAPH_MARKER = "<<<PARAGRAPH_BREAK>>>"

        # Нормализуем комбинации переносов
        tmp = text.replace('\r\n', '\n').replace('\r', '\n')
        # Двойные и более переносы считаем границами параграфов
        tmp = re.sub(r'\n{2,}', PARAGRAPH_MARKER, tmp)
        # Оставшиеся одиночные переносы превращаем в пробел
        tmp = tmp.replace('\n', ' ')

        # Приводим табы к пробелам
        cleaned = tmp.replace('\t', ' ')

        # Удаляем только управляющие непечатаемые символы (кроме пробела)
        cleaned = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F]', ' ', cleaned)
        
        # Удаляем множественные пробелы и заменяем на один
        cleaned = ' '.join(cleaned.split())
        
        # Убираем пробелы в начале и конце
        cleaned = cleaned.strip()

        # Восстанавливаем разделы как два перевода строки между абзацами
        cleaned = cleaned.replace(PARAGRAPH_MARKER, "\n\n")
        
        return cleaned
    except Exception as e:
        print(f"Ошибка при очистке текста: {e}")
        import traceback
        traceback.print_exc()
        return text  # Возвращаем исходный текст в случае ошибки

def extract_text_from_docx(file_path, clean_text_func=None):
    """Обертка над core.doc_reader.extract_text_from_docx."""
    return extract_text_from_docx_core(file_path, clean_text_func=clean_text_func or clean_text_for_api)

def iter_block_items(doc):
    """Обертка над core.doc_reader.iter_block_items."""
    for item in iter_block_items_core(doc):
        yield item


def extract_text_and_tables_from_docx(file_path, clean_text_func=None):
    """Обертка над core.doc_reader.extract_text_and_tables_from_docx."""
    return extract_text_and_tables_from_docx_core(file_path, clean_text_func=clean_text_func or clean_text_for_api)


def extract_table_text(table, table_number=1, table_title=""):
    """Обертка над core.doc_reader.extract_table_text."""
    return extract_table_text_core(table, table_number=table_number, table_title=table_title)

def call_ai_api(prompt, *, debug_request_path=None, debug_response_path=None, chunk_mode=False):
    """Вызов API ИИ для генерации тест-кейсов - используется только Леопольд"""
    try:
        return call_leopold_api(
            prompt,
            debug_request_path=debug_request_path,
            debug_response_path=debug_response_path,
            chunk_mode=chunk_mode,
        )
    except Exception as e:
        print(f"Ошибка при вызове API ИИ: {e}")
        raise


def parse_ai_response_to_test_cases(ai_response, debug_file_path=None):
    """Обертка над core.parse_engine.parse_ai_response_to_test_cases."""
    return parse_ai_response_to_test_cases_core(
        ai_response,
        upload_folder=UPLOAD_FOLDER,
        debug_file_path=debug_file_path
    )


def parse_csv_line_flexible(line):
    """Обертка над core.parse_engine.parse_csv_line_flexible."""
    return parse_csv_line_flexible_core(line)


def extract_test_cases_from_text(text):
    """Обертка над core.parse_engine.extract_test_cases_from_text."""
    return extract_test_cases_from_text_core(text)


def consolidate_table_test_cases(test_cases, tables_meta=None):
    """Обертка над core.table_engine.consolidate_table_test_cases."""
    return consolidate_table_test_cases_core(test_cases, tables_meta=tables_meta)


def build_table_driven_test_cases(tables_meta):
    """Обертка над core.table_engine.build_table_driven_test_cases."""
    return build_table_driven_test_cases_core(tables_meta)


def remove_ai_table_row_cases(ai_cases, tables_meta):
    """Обертка над core.table_engine.remove_ai_table_row_cases."""
    return remove_ai_table_row_cases_core(ai_cases, tables_meta)


def split_text_into_chunks(text, max_chunks=4):
    """Делит текст на 3-4 части по границам абзацев (\\n\\n), чтобы не рвать структурные блоки."""
    if not text:
        return [""]

    # Границы абзацев из clean_text_for_api
    sections = [s.strip() for s in str(text).split("\n\n") if s.strip()]
    if not sections:
        return [str(text)]

    if len(sections) <= max_chunks:
        return sections

    # Делим по объему текста, чтобы каждая часть была заметно короче (а не только по кол-ву абзацев)
    total_chars = sum(len(s) for s in sections)
    target_chars = max(500, math.ceil(total_chars / max_chunks))
    chunks = []
    cur = []
    cur_len_chars = 0

    for sec in sections:
        cur.append(sec)
        cur_len_chars += len(sec)
        # Завершаем кусок, когда достигли целевого объема, но не превышаем max_chunks
        if cur_len_chars >= target_chars and len(chunks) < max_chunks - 1:
            chunks.append("\n\n".join(cur))
            cur = []
            cur_len_chars = 0

    if cur:
        chunks.append("\n\n".join(cur))

    # Ограничиваем количество чанков максимумом
    return chunks[:max_chunks]


def is_gateway_timeout_error(exc):
    s = str(exc).lower()
    return ("504" in s) or ("gateway time-out" in s) or ("gateway timeout" in s)

def get_fallback_test_cases():
    """Обертка над core.parse_engine.get_fallback_test_cases."""
    return get_fallback_test_cases_core()

def simulate_neural_network_processing(
    prompt,
    debug_file_path=None,
    debug_request_path=None,
    debug_response_path=None,
    chunk_mode=False,
):
    """Обработка промта через API ИИ"""
    try:
        print("=" * 80)
        print("НАЧАЛО ОБРАБОТКИ ПРОМТА ЧЕРЕЗ ИИ")
        print(f"chunk_mode={chunk_mode}")
        print("=" * 80)
        print(f"Длина промта: {len(prompt)} символов")
        print(f"Первые 500 символов промта:\n{prompt[:500]}")
        print("=" * 80)
        
        # Вызываем API ИИ
        print("Вызываем API ИИ...")
        ai_response = call_ai_api(
            prompt,
            debug_request_path=debug_request_path,
            debug_response_path=debug_response_path,
            chunk_mode=chunk_mode,
        )
        print(f"Получен ответ от ИИ, длина: {len(ai_response) if ai_response else 0} символов")
        
        if not ai_response:
            print("ОШИБКА: ИИ вернул пустой ответ!")
            save_error_to_file("ИИ вернул пустой ответ", prompt)
            return get_fallback_test_cases()
        
        # Парсим ответ и преобразуем в тест-кейсы
        print("Начинаем парсинг ответа ИИ...")
        test_cases = parse_ai_response_to_test_cases(ai_response, debug_file_path=debug_file_path)
        print(f"Распарсено тест-кейсов: {len(test_cases)}")
        
        if not test_cases or (len(test_cases) == 1 and test_cases[0].get('Status') == 'Error'):
            print("ВНИМАНИЕ: Не удалось распарсить ответ ИИ или получены только ошибки")
            save_error_to_file("Не удалось распарсить ответ ИИ", prompt, ai_response)
        
        return test_cases
    except Exception as e:
        print(f"ОШИБКА при обработке через ИИ: {e}")
        import traceback
        error_trace = traceback.format_exc()
        print(error_trace)
        # Если это 504 Gateway Time-out — пробрасываем наверх,
        # чтобы process_documents мог сделать chunking документа и повторить.
        if "504" in str(e) or "Gateway Time-out" in str(e):
            raise
        # Сохраняем информацию об ошибке
        save_error_to_file(f"Ошибка при обработке: {str(e)}", prompt, error_trace=error_trace)
        # В случае ошибки возвращаем fallback данные
        return get_fallback_test_cases()

def save_error_to_file(error_message, prompt, ai_response=None, error_trace=None):
    """Сохранение информации об ошибке в файл для отладки"""
    try:
        os.makedirs(UPLOAD_FOLDER, exist_ok=True)
        error_file = os.path.join(UPLOAD_FOLDER, 'last_error.txt')
        
        with open(error_file, 'w', encoding='utf-8') as f:
            f.write("=" * 80 + "\n")
            f.write("ИНФОРМАЦИЯ ОБ ОШИБКЕ\n")
            f.write("=" * 80 + "\n\n")
            f.write(f"Ошибка: {error_message}\n\n")
            f.write(f"Провайдер ИИ: {AI_PROVIDER}\n\n")
            f.write("Промт (первые 1000 символов):\n")
            f.write(prompt[:1000] + "\n\n")
            
            if ai_response:
                f.write("Ответ ИИ:\n")
                f.write(str(ai_response) + "\n\n")
            
            if error_trace:
                f.write("Трассировка ошибки:\n")
                f.write(error_trace + "\n")
            
            f.write("=" * 80 + "\n")
        
        print(f"Информация об ошибке сохранена в: {error_file}")
    except Exception as e:
        print(f"Не удалось сохранить информацию об ошибке: {e}")

def generate_csv(test_cases):
    """Обертка над core.csv_writer.generate_csv."""
    return generate_csv_core(test_cases)

if __name__ == '__main__':
    port = int(os.getenv('PORT', '5000'))
    use_reloader = os.getenv('FLASK_USE_RELOADER', '').lower() in ('1', 'true', 'yes')
    if os.name == 'nt' and os.getenv('FLASK_USE_RELOADER') is None:
        use_reloader = False

    print(f"Откройте: http://127.0.0.1:{port}")
    try:
        app.run(
            debug=True,
            host='127.0.0.1',
            port=port,
            threaded=True,
            use_reloader=use_reloader,
        )
    except OSError as e:
        if "Address already in use" in str(e) or "10048" in str(e):
            print("Порт 5000 уже используется. Пробуем 5001...")
            app.run(
                debug=True,
                host='127.0.0.1',
                port=5001,
                threaded=True,
                use_reloader=use_reloader,
            )
        else:
            print(f"Ошибка запуска сервера: {e}")
    except Exception as e:
        print(f"Не удалось запустить приложение: {e}")