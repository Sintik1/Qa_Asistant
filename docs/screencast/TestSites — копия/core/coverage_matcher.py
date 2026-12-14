"""Rule-based аудит покрытия: требования документа ↔ сгенерированные test cases."""
import re

from core.coverage_index import normalize_requirement_id

_REQ_TAG_RE = re.compile(r"\[REQ:\s*([^\]]+)\]", re.IGNORECASE)
_GENERIC_WORDS = {
    "для", "при", "или", "как", "что", "это", "если", "над", "под", "без", "все",
    "the", "and", "for", "with", "from", "that", "this",
}


def _compact(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _tokens(text):
    words = re.findall(r"[A-Za-zА-Яа-яЁё0-9]{3,}", str(text or "").lower())
    return {w for w in words if w not in _GENERIC_WORDS}


def extract_requirement_ids_from_case(case):
    """Достаёт явные ID требований из Name/Step/Expected."""
    blob = " ".join(
        str(case.get(k, "") or "")
        for k in ("Name", "Step", "Expected Result")
    )
    ids = []
    for tag_value in _REQ_TAG_RE.findall(blob):
        ids.extend(re.split(r"[,;/\s]+", tag_value))

    ids.extend(
        re.findall(
            r"\b(?:FR|NFR|REQ|BR|UC)-[A-Za-zА-Яа-я0-9._-]+\b|\b\d+(?:\.\d+)+\b|TABLE_\d+_ROW_\d+",
            blob,
            flags=re.IGNORECASE,
        )
    )
    out = []
    seen = set()
    for value in ids:
        normalized = normalize_requirement_id(value)
        if normalized and normalized not in seen:
            seen.add(normalized)
            out.append(normalized)
    return out


def case_blob(case):
    return _compact(
        " ".join(
            str(case.get(k, "") or "")
            for k in ("Name", "Step", "Expected Result")
        )
    )


def _id_is_specific(req_id):
    text = str(req_id or "")
    return bool(
        text
        and (
            len(text) >= 4
            or "_" in text
            or "-" in text
            or not text.isdigit()
        )
    )


def _dedupe_ids(ids):
    out = []
    seen = set()
    for value in ids or []:
        normalized = normalize_requirement_id(value)
        if normalized and normalized not in seen:
            seen.add(normalized)
            out.append(normalized)
    return out


def _match_table_row_requirement_ids(case, requirement_index):
    """Точное сопоставление table-driven кейса с одной строкой TABLE_N_ROW_M."""
    step = _compact(case.get("Step", ""))
    if "проверить соответствие строки таблицы" not in step.lower():
        return []

    existing = _dedupe_ids(case.get("requirement_ids") or [])
    table_ids = [
        normalize_requirement_id(req_id)
        for req_id in existing
        if str(req_id or "").upper().startswith("TABLE_")
    ]
    if table_ids:
        return table_ids[:1]

    step_payload = step.split(":", 1)[-1].strip().lower()
    for req in requirement_index or []:
        if req.get("source") != "table_row":
            continue
        req_id = normalize_requirement_id(req.get("id"))
        req_text = _compact(req.get("text")).lower()
        if not req_id or not req_text:
            continue
        if req_text in step_payload or step_payload in req_text:
            return [req_id]
    return []


def infer_requirement_matches(case, requirement_index, min_overlap=0.28):
    """Возвращает ID требований, к которым относится кейс."""
    table_ids = _match_table_row_requirement_ids(case, requirement_index)
    if table_ids:
        return table_ids

    explicit = extract_requirement_ids_from_case(case)
    req_by_id = {normalize_requirement_id(r.get("id")): r for r in requirement_index or []}
    matches = _dedupe_ids([rid for rid in explicit if rid in req_by_id])
    if matches:
        return matches

    blob = case_blob(case)
    blob_lower = blob.lower()
    blob_tokens = _tokens(blob)
    if not blob_tokens:
        return []

    inferred = []
    for req in requirement_index or []:
        req_id = normalize_requirement_id(req.get("id"))
        req_text = _compact(req.get("text"))
        if _id_is_specific(req_id) and req_id.lower() in blob_lower:
            inferred.append(req_id)
            continue
        if req.get("source") == "table_row" and req_text[:50].lower() in blob_lower:
            inferred.append(req_id)
            continue
        req_tokens = _tokens(req_text)
        if not req_tokens:
            continue
        overlap = len(blob_tokens & req_tokens) / max(len(req_tokens), 1)
        if overlap >= min_overlap and len(blob_tokens & req_tokens) >= 3:
            inferred.append(req_id)
    return _dedupe_ids(inferred)[:3]


def annotate_cases_with_requirement_ids(test_cases, requirement_index):
    """Возвращает копии кейсов с внутренним полем requirement_ids."""
    annotated = []
    for case in test_cases or []:
        if not isinstance(case, dict):
            continue
        updated = dict(case)
        existing = updated.get("requirement_ids")
        if existing:
            ids = [normalize_requirement_id(x) for x in existing]
        else:
            ids = infer_requirement_matches(updated, requirement_index)
        updated["requirement_ids"] = _dedupe_ids(ids)
        annotated.append(updated)
    return annotated


def build_coverage_report(requirement_index, test_cases):
    """Строит отчёт покрытия и подозрительных кейсов."""
    annotated = annotate_cases_with_requirement_ids(test_cases, requirement_index)
    req_ids = [normalize_requirement_id(r.get("id")) for r in requirement_index or [] if r.get("id")]
    req_set = set(req_ids)
    coverage = {rid: [] for rid in req_ids}
    unanchored = []

    for idx, case in enumerate(annotated):
        ids = _dedupe_ids([rid for rid in case.get("requirement_ids", []) if rid in req_set])
        if not ids:
            unanchored.append(
                {
                    "case_index": idx,
                    "name": str(case.get("Name", ""))[:160],
                    "step_preview": str(case.get("Step", ""))[:240],
                }
            )
            continue
        for rid in ids:
            coverage.setdefault(rid, []).append(idx)

    covered = [rid for rid, case_idxs in coverage.items() if case_idxs]
    uncovered = [rid for rid, case_idxs in coverage.items() if not case_idxs]
    over_covered = [
        {"requirement_id": rid, "case_indexes": case_idxs}
        for rid, case_idxs in coverage.items()
        if len(case_idxs) > 2
    ]
    total = len(req_ids)
    coverage_pct = round((len(covered) / total) * 100, 2) if total else 0.0

    return {
        "requirements_total": total,
        "cases_total": len(annotated),
        "coverage_pct": coverage_pct,
        "covered": covered,
        "uncovered": uncovered[:200],
        "uncovered_count": len(uncovered),
        "unanchored": unanchored[:200],
        "unanchored_count": len(unanchored),
        "over_covered": over_covered[:200],
        "over_covered_count": len(over_covered),
        "case_requirement_map": {
            str(idx): case.get("requirement_ids", [])
            for idx, case in enumerate(annotated)
        },
    }
