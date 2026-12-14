"""Генерация тест-кейсов по чанкам (большие документы)."""
import hashlib
import json
import os
import re

from core import chunk_config
from core.chunk_merge import filter_incomplete_test_cases, merge_chunk_test_cases
from core.chunk_planner import ChunkPlan
from core.coverage_index import format_requirements_block, requirements_for_text


def build_chunk_user_prompt(
    cleaned_prompt,
    chunk,
    chunks_total,
    *,
    requirements_placeholders,
    templates_placeholders,
    templates_text="",
    include_templates=False,
    requirements_block="",
):
    """Промпт пользователя для одного фрагмента (без полного ТЗ)."""
    shell = str(cleaned_prompt or "")
    for placeholder in requirements_placeholders or []:
        shell = re.sub(re.escape(placeholder), "", shell, flags=re.IGNORECASE)
    tpl_body = templates_text if include_templates else ""
    for placeholder in templates_placeholders or []:
        if tpl_body:
            shell = re.sub(
                re.escape(placeholder),
                tpl_body,
                shell,
                flags=re.IGNORECASE,
            )
        else:
            shell = re.sub(re.escape(placeholder), "", shell, flags=re.IGNORECASE)
    shell = re.sub(r"\n{3,}", "\n\n", shell).strip()

    if chunk.text:
        header = (
            f"=== Требования (фрагмент {chunk.index + 1}/{chunks_total}: "
            f"{chunk.title}) ===\n"
            f"{chunk.text}"
        )
        parts = [p for p in (shell, requirements_block, header) if p]
        return "\n\n".join(parts).strip()
    return shell


def generate_test_cases_chunked(
    chunk_plan,
    *,
    cleaned_prompt,
    requirements_placeholders,
    templates_placeholders,
    templates_text,
    project_id,
    build_smart_prompt_engine,
    simulate_neural_network_processing,
    parse_chunk_timeout=None,
    debug_run_dir=None,
    log_fn=None,
    requirement_index=None,
):
    """
    Последовательно обрабатывает чанки через Leopold.
    Возвращает (ai_test_cases, processing_info).
    """
    log = log_fn or (lambda _msg: None)
    is_timeout = parse_chunk_timeout or _default_is_timeout

    if chunk_plan.mode == "blocked":
        raise ValueError("; ".join(chunk_plan.warnings) or "Документ слишком большой")

    chunks = chunk_plan.chunks or []
    if not chunks:
        return [], _processing_info(chunk_plan, [], [])

    if debug_run_dir:
        _save_chunk_plan(debug_run_dir, chunk_plan)

    few_shot_mode = "chunk_light" if chunk_plan.mode in ("chunked", "chunked_strict") else "normal"
    chunk_results = []
    chunks_total = len(chunks)
    leopold_meta = {
        "leopold_chunk_mode": True,
        "leopold_system_prompt_mode": (
            "chunk_strict" if chunk_config.chunk_strict_system_prompt_enabled() else "default"
        ),
    }

    for chunk in chunks:
        log(f"Чанк {chunk.index + 1}/{chunks_total}: {chunk.title} ({chunk.char_count} симв.)")
        include_templates = chunk.index == 0
        chunk_requirements = []
        requirements_block = ""
        if chunk_config.chunk_requirement_grounding_enabled():
            chunk_requirements = requirements_for_text(requirement_index or [], chunk.text)
            requirements_block = format_requirements_block(chunk_requirements)
            if requirement_index and not chunk_requirements:
                log(
                    f"WARNING: Фрагмент {chunk.index + 1} «{chunk.title}»: "
                    "нет match в индексе требований, отправляем по тексту чанка без REQUIREMENTS_IN_THIS_FRAGMENT"
                )
        base_prompt = build_chunk_user_prompt(
            cleaned_prompt,
            chunk,
            chunks_total,
            requirements_placeholders=requirements_placeholders,
            templates_placeholders=templates_placeholders,
            templates_text=templates_text,
            include_templates=include_templates,
            requirements_block=requirements_block,
        )
        chunk_context = {
            "index": chunk.index + 1,
            "total": chunks_total,
            "title": chunk.title,
        }
        # Для совместимости с версиями, где build_smart_prompt_engine
        # ещё не принимает chunk_context, пробуем сначала с аргументом,
        # при TypeError — без него.
        try:
            prompt_engine = build_smart_prompt_engine(
                base_prompt=base_prompt,
                requirements_text=chunk.text,
                templates_text=templates_text if include_templates else "",
                project_id=project_id,
                few_shot_mode=few_shot_mode,
                chunk_context=chunk_context,
            )
        except TypeError:
            prompt_engine = build_smart_prompt_engine(
                base_prompt=base_prompt,
                requirements_text=chunk.text,
                templates_text=templates_text if include_templates else "",
                project_id=project_id,
                few_shot_mode=few_shot_mode,
            )
        full_prompt = prompt_engine.get("full_prompt", base_prompt)
        chunk_prefix = f"chunk_{chunk.index + 1}"
        raw_path = None
        request_path = None
        response_path = None
        if debug_run_dir:
            raw_path = os.path.join(debug_run_dir, f"{chunk_prefix}_raw_ai.txt")
            request_path = os.path.join(debug_run_dir, f"{chunk_prefix}_request.json")
            response_path = os.path.join(debug_run_dir, f"{chunk_prefix}_response.json")
            with open(
                os.path.join(debug_run_dir, f"{chunk_prefix}_prompt.txt"),
                "w",
                encoding="utf-8",
            ) as f:
                f.write(full_prompt)

        try:
            cases = simulate_neural_network_processing(
                full_prompt,
                debug_file_path=raw_path,
                debug_request_path=request_path,
                debug_response_path=response_path,
                chunk_mode=True,
            )
            cases, validation_warning = _filter_invalid_chunk_cases(cases or [], chunk.text)
            chunk_entry = {
                "index": chunk.index,
                "title": chunk.title,
                "cases": cases or [],
                "ok": True,
                "warning": validation_warning,
                "cases_count": len(cases or []),
            }
            if validation_warning:
                log(f"WARNING: Фрагмент {chunk.index + 1}: {validation_warning}")
            chunk_results.append(chunk_entry)
            if debug_run_dir:
                with open(
                    os.path.join(debug_run_dir, f"{chunk_prefix}_cases.json"),
                    "w",
                    encoding="utf-8",
                ) as f:
                    json.dump(cases or [], f, ensure_ascii=False, indent=2)
                _save_chunk_meta(
                    debug_run_dir,
                    chunk_prefix,
                    chunk,
                    chunk_entry,
                    files={
                        "prompt": f"{chunk_prefix}_prompt.txt",
                        "request": f"{chunk_prefix}_request.json",
                        "response": f"{chunk_prefix}_response.json",
                        "raw_ai": f"{chunk_prefix}_raw_ai.txt",
                        "cases": f"{chunk_prefix}_cases.json",
                    },
                    leopold_meta={
                        **leopold_meta,
                        "requirement_ids": [r.get("id") for r in chunk_requirements],
                    },
                )
                log(f"Чанк {chunk.index + 1}: сохранены {chunk_prefix}_request.json / _response.json")
        except Exception as exc:
            warning = f"Фрагмент {chunk.index + 1} «{chunk.title}»: {exc}"
            if is_timeout(exc):
                warning = (
                    f"Фрагмент {chunk.index + 1} «{chunk.title}»: "
                    "таймаут Leopold, фрагмент пропущен"
                )
            log(f"WARNING: {warning}")
            chunk_results.append({
                "index": chunk.index,
                "title": chunk.title,
                "cases": [],
                "ok": False,
                "warning": warning,
                "cases_count": 0,
            })
            if debug_run_dir:
                _save_chunk_meta(
                    debug_run_dir,
                    chunk_prefix,
                    chunk,
                    chunk_results[-1],
                    files={
                        "prompt": f"{chunk_prefix}_prompt.txt",
                        "request": f"{chunk_prefix}_request.json",
                        "response": f"{chunk_prefix}_response.json",
                        "raw_ai": f"{chunk_prefix}_raw_ai.txt",
                        "cases": f"{chunk_prefix}_cases.json",
                    },
                    leopold_meta={
                        **leopold_meta,
                        "requirement_ids": [r.get("id") for r in chunk_requirements],
                    },
                )

    ai_cases, merge_warnings = merge_chunk_test_cases([], chunk_results)
    warnings = list(chunk_plan.warnings) + merge_warnings
    info = _processing_info(chunk_plan, chunk_results, warnings)
    info["ai_cases"] = len(ai_cases)
    if debug_run_dir:
        _save_chunks_manifest(debug_run_dir, chunk_plan, chunk_results)
    return ai_cases, info


def _processing_info(chunk_plan, chunk_results, warnings):
    ok = sum(1 for c in chunk_results if c.get("ok"))
    failed = len(chunk_results) - ok
    return {
        "mode": chunk_plan.mode,
        "prose_chars": chunk_plan.prose_chars,
        "chunks_total": len(chunk_results),
        "chunks_ok": ok,
        "chunks_failed": failed,
        "truncated": chunk_plan.truncated,
        "warnings": warnings,
    }


def _save_chunk_plan(debug_run_dir, chunk_plan):
    payload = {
        "mode": chunk_plan.mode,
        "prose_chars": chunk_plan.prose_chars,
        "truncated": chunk_plan.truncated,
        "warnings": chunk_plan.warnings,
        "chunks": [
            {
                "index": c.index,
                "title": c.title,
                "char_count": c.char_count,
                "section_id": getattr(c, "section_id", ""),
                "section_title": getattr(c, "section_title", c.title),
                "part_index": getattr(c, "part_index", 1),
                "parts_total": getattr(c, "parts_total", 1),
                "fingerprint": _chunk_fingerprint(c.text),
                "text_preview": (c.text or "")[:500],
            }
            for c in chunk_plan.chunks
        ],
    }
    path = os.path.join(debug_run_dir, "chunk_plan.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _save_chunk_meta(debug_run_dir, chunk_prefix, chunk, chunk_entry, files, leopold_meta=None):
    meta = {
        "chunk_index": chunk.index + 1,
        "title": chunk.title,
        "char_count": chunk.char_count,
        "ok": chunk_entry.get("ok"),
        "cases_count": chunk_entry.get("cases_count", 0),
        "warning": chunk_entry.get("warning", ""),
        "files": files,
    }
    if leopold_meta:
        meta.update(leopold_meta)
    path = os.path.join(debug_run_dir, f"{chunk_prefix}_meta.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def _save_chunks_manifest(debug_run_dir, chunk_plan, chunk_results):
    entries = []
    for chunk in chunk_plan.chunks or []:
        prefix = f"chunk_{chunk.index + 1}"
        result = next((r for r in chunk_results if r.get("index") == chunk.index), {})
        entries.append({
            "index": chunk.index + 1,
            "title": chunk.title,
            "char_count": chunk.char_count,
            "section_id": getattr(chunk, "section_id", ""),
            "section_title": getattr(chunk, "section_title", chunk.title),
            "part_index": getattr(chunk, "part_index", 1),
            "parts_total": getattr(chunk, "parts_total", 1),
            "fingerprint": _chunk_fingerprint(chunk.text),
            "ok": result.get("ok", False),
            "cases_count": len(result.get("cases") or []),
            "warning": result.get("warning", ""),
            "artifacts": {
                "prompt": f"{prefix}_prompt.txt",
                "request": f"{prefix}_request.json",
                "response": f"{prefix}_response.json",
                "raw_ai": f"{prefix}_raw_ai.txt",
                "cases": f"{prefix}_cases.json",
                "meta": f"{prefix}_meta.json",
            },
        })
    manifest = {
        "mode": chunk_plan.mode,
        "chunks_total": len(entries),
        "chunks_ok": sum(1 for e in entries if e.get("ok")),
        "chunks_failed": sum(1 for e in entries if not e.get("ok")),
        "chunks": entries,
        "note": (
            "Для каждого чанка: chunk_N_request.json и chunk_N_response.json — "
            "полные тела запроса/ответа Leopold API."
        ),
    }
    path = os.path.join(debug_run_dir, "chunks_manifest.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def _default_is_timeout(exc):
    text = str(exc).lower()
    return "504" in text or "gateway time-out" in text or "gateway timeout" in text


def _chunk_fingerprint(text):
    normalized = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


_PRIORITY_STATUSES = {"critical", "high", "medium", "low"}
_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")


def _normalize_priority_status(case):
    """LLM иногда пишет приоритет в Status вместо Approved — не удаляем такие кейсы."""
    status = str(case.get("Status") or "").strip()
    if status.lower() in _PRIORITY_STATUSES:
        updated = dict(case)
        updated["Status"] = "Approved"
        return updated
    return case


def _filter_invalid_chunk_cases(cases, chunk_text):
    """Отсекает явные ответы не в формате текущего русского chunk prompt."""
    if not cases:
        return [], ""

    chunk_is_russian = bool(_CYRILLIC_RE.search(str(chunk_text or "")))
    filtered = []
    removed = 0
    for case in cases or []:
        if not isinstance(case, dict):
            removed += 1
            continue
        name = str(case.get("Name") or "")
        status = str(case.get("Status") or "")
        blob = " ".join(
            str(case.get(k, "") or "")
            for k in ("Name", "Step", "Expected Result")
        )
        bad_name = bool(re.match(r"^Check_[A-Za-z0-9_]+$", name))
        no_cyrillic_for_russian_chunk = chunk_is_russian and not _CYRILLIC_RE.search(blob)
        if bad_name or no_cyrillic_for_russian_chunk:
            removed += 1
            continue
        filtered.append(_normalize_priority_status(case))

    filtered, incomplete_stats = filter_incomplete_test_cases(filtered, return_stats=True)
    removed += incomplete_stats.get("incomplete_removed", 0)

    warning = ""
    if removed:
        warning = f"отфильтровано невалидных/чужих кейсов: {removed}"
    return filtered, warning
