import json
from io import BytesIO

from docx import Document

from core.requirements_assessment import CLASSIFICATION_SECTION_TITLES, ISSUE_SECTION_TITLES


def _cell(value, width):
    text = str(value or "").replace("\n", " ").replace("\r", " ")
    if len(text) > width:
        return text[: width - 3] + "..."
    return text.ljust(width)


def _format_table(headers, rows):
    if not headers:
        return ""
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            if idx < len(widths):
                widths[idx] = max(widths[idx], len(str(cell or "")))
    widths = [min(w, 40) for w in widths]

    header_line = " | ".join(_cell(h, widths[i]) for i, h in enumerate(headers))
    separator = "-+-".join("-" * widths[i] for i in range(len(headers)))
    body_lines = []
    for row in rows:
        cells = []
        for idx, header in enumerate(headers):
            value = row[idx] if idx < len(row) else ""
            cells.append(_cell(value, widths[idx]))
        body_lines.append(" | ".join(cells))
    return "\n".join([header_line, separator, *body_lines])


def _bullet_lines(items, *, text_key="text", ref_key="ref", recommendation_key="recommendation"):
    lines = []
    for item in items:
        if isinstance(item, str):
            lines.append(f"- {item}")
            continue
        text = str(item.get(text_key) or item.get("description") or "").strip()
        if not text:
            continue
        ref = str(item.get(ref_key) or "").strip()
        recommendation = str(item.get(recommendation_key) or "").strip()
        if ref and ref != "—":
            lines.append(f"- [{ref}] {text}")
        else:
            lines.append(f"- {text}")
        if recommendation:
            lines.append(f"  Рекомендация: {recommendation}")
    return lines


def generate_text_report(analysis, *, metadata=None):
    """Текстовый отчёт: только результат анализа нейросети."""
    meta = metadata or {}
    lines = [
        "=" * 80,
        "ОТЧЁТ: ПРЕДОЦЕНКА ТРЕБОВАНИЙ",
        "=" * 80,
    ]

    if meta.get("run_id"):
        lines.append(f"Run ID: {meta['run_id']}")
    if meta.get("created_at"):
        lines.append(f"Дата: {meta['created_at']}")
    if meta.get("language"):
        lines.append(f"Язык анализа: {meta['language']}")
    lines.append("")

    summary = str(analysis.get("summary") or "").strip()
    if summary:
        lines.extend(["КРАТКИЙ ИТОГ", "-" * 80, summary, ""])

    lang = analysis.get("language_detected")
    if lang:
        lines.extend([f"Язык документа: {lang}", ""])

    issues = analysis.get("issues") or {}
    for key, title in ISSUE_SECTION_TITLES.items():
        items = issues.get(key) or []
        if not items:
            continue
        lines.extend([title + ":", "-" * 80])
        lines.extend(_bullet_lines(items))
        lines.append("")

    classification = analysis.get("classification") or {}
    for key, title in CLASSIFICATION_SECTION_TITLES.items():
        items = classification.get(key) or []
        if not items:
            continue
        lines.extend([title + ":", "-" * 80])
        for item in items:
            if isinstance(item, str):
                lines.append(f"- {item}")
                continue
            item_id = str(item.get("id") or "—")
            item_title = str(item.get("title") or "").strip()
            description = str(item.get("description") or "").strip()
            if item_title:
                lines.append(f"- {item_id}. {item_title}: {description}")
            else:
                lines.append(f"- {item_id}. {description}")
        lines.append("")

    time_est = analysis.get("time_estimate") or {}
    lines.extend(["Оценка времени тестирования:", "-" * 80])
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
    except (TypeError, ValueError):
        pass
    lines.append(f"Основное время: {base_days} дн.")
    if buffer_days:
        lines.append(f"Запас ({time_est.get('buffer_percent', 30)}%): {buffer_days} дн.")
    lines.append(f"Итого: {time_est.get('total_with_buffer_days', 0)} дн.")
    if time_est.get("is_fallback"):
        lines.append("Примечание: оценка рассчитана автоматически (нейросеть не заполнила детализацию).")
    lines.append("")

    breakdown = time_est.get("breakdown") or []
    if breakdown:
        rows = []
        for idx, row in enumerate(breakdown, start=1):
            rows.append([
                idx,
                row.get("area", "—"),
                row.get("days", 0),
                row.get("complexity", "—"),
                row.get("notes", ""),
            ])
        lines.append(_format_table(
            ["№", "Область", "Дней", "Сложность", "Примечания"],
            rows,
        ))
        lines.append("")

    if analysis.get("parse_error") and analysis.get("raw_response"):
        lines.extend([
            "Сырой ответ нейросети",
            "-" * 80,
            str(analysis.get("raw_response"))[:15000],
            "",
        ])

    lines.append("=" * 80)
    return "\n".join(lines).encode("utf-8")


def generate_json_report(analysis, *, metadata=None):
    payload = {
        "metadata": metadata or {},
        "analysis": analysis,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def generate_docx_report(analysis, *, metadata=None):
    doc = Document()
    doc.add_heading("Отчёт: предоценка требований", level=0)

    meta = metadata or {}
    if meta.get("run_id"):
        doc.add_paragraph(f"Run ID: {meta['run_id']}")
    if meta.get("created_at"):
        doc.add_paragraph(f"Дата: {meta['created_at']}")

    summary = str(analysis.get("summary") or "").strip()
    if summary:
        doc.add_heading("Краткий итог", level=1)
        doc.add_paragraph(summary)

    lang = analysis.get("language_detected")
    if lang:
        doc.add_paragraph(f"Язык документа: {lang}")

    _add_issues_section(doc, analysis.get("issues") or {})
    _add_classification_section(doc, analysis.get("classification") or {})
    _add_time_section(doc, analysis.get("time_estimate") or {})

    if analysis.get("parse_error") and analysis.get("raw_response"):
        doc.add_heading("Сырой ответ нейросети", level=1)
        doc.add_paragraph(str(analysis.get("raw_response"))[:15000])

    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer.read()


def generate_pdf_report(analysis, *, metadata=None):
    try:
        from fpdf import FPDF
    except ImportError as exc:
        raise RuntimeError(
            "Для экспорта PDF установите пакет fpdf2: pip install fpdf2"
        ) from exc

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(0, 10, "Requirements Pre-Assessment Report", ln=True)
    pdf.set_font("Helvetica", size=10)

    meta = metadata or {}
    if meta.get("run_id"):
        pdf.cell(0, 8, f"Run ID: {meta['run_id']}", ln=True)
    if meta.get("created_at"):
        pdf.cell(0, 8, f"Date: {meta['created_at']}", ln=True)

    summary = str(analysis.get("summary") or "").strip()
    if summary:
        pdf.ln(4)
        pdf.set_font("Helvetica", style="B", size=11)
        pdf.cell(0, 8, "Summary", ln=True)
        pdf.set_font("Helvetica", size=10)
        pdf.multi_cell(0, 6, _pdf_safe(summary))

    time_est = analysis.get("time_estimate") or {}
    pdf.ln(2)
    pdf.set_font("Helvetica", style="B", size=11)
    pdf.cell(0, 8, "Time estimate", ln=True)
    pdf.set_font("Helvetica", size=10)
    base_days = time_est.get("base_days", time_est.get("total_days", 0))
    buffer_days = time_est.get("buffer_days", 0)
    pdf.multi_cell(
        0,
        6,
        _pdf_safe(
            f"Base days: {base_days}; Buffer: {buffer_days}; "
            f"Total: {time_est.get('total_with_buffer_days', 0)}"
        ),
    )

    issues = analysis.get("issues") or {}
    for section_key, title in ISSUE_SECTION_TITLES.items():
        items = issues.get(section_key) or []
        if not items:
            continue
        pdf.ln(2)
        pdf.set_font("Helvetica", style="B", size=11)
        pdf.cell(0, 8, title, ln=True)
        pdf.set_font("Helvetica", size=10)
        for item in items[:20]:
            line = f"- {item.get('text', '')}"
            pdf.multi_cell(0, 6, _pdf_safe(line))

    classification = analysis.get("classification") or {}
    for section_key, title in CLASSIFICATION_SECTION_TITLES.items():
        items = classification.get(section_key) or []
        if not items:
            continue
        pdf.ln(2)
        pdf.set_font("Helvetica", style="B", size=11)
        pdf.cell(0, 8, title, ln=True)
        pdf.set_font("Helvetica", size=10)
        for item in items[:30]:
            line = f"- {item.get('description', '')}"
            pdf.multi_cell(0, 6, _pdf_safe(line))

    raw = pdf.output()
    return raw if isinstance(raw, (bytes, bytearray)) else raw.encode("latin-1")


def _pdf_safe(text):
    return (
        str(text or "")
        .replace("\u2014", "-")
        .replace("\u2013", "-")
        .encode("latin-1", errors="replace")
        .decode("latin-1")
    )


def _add_issues_section(doc, issues):
    for key, title in ISSUE_SECTION_TITLES.items():
        items = issues.get(key) or []
        if not items:
            continue
        doc.add_heading(title, level=1)
        for item in items:
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            doc.add_paragraph(text, style="List Bullet")
            rec = item.get("recommendation")
            if rec:
                doc.add_paragraph(f"Рекомендация: {rec}")


def _add_classification_section(doc, classification):
    for key, title in CLASSIFICATION_SECTION_TITLES.items():
        items = classification.get(key) or []
        if not items:
            continue
        doc.add_heading(title, level=1)
        for item in items:
            description = str(item.get("description") or "").strip()
            if description:
                doc.add_paragraph(description, style="List Bullet")


def _add_time_section(doc, time_estimate):
    doc.add_heading("Оценка времени тестирования", level=1)
    base_days = time_estimate.get("base_days", time_estimate.get("total_days", 0))
    buffer_days = time_estimate.get("buffer_days")
    if buffer_days is None:
        buffer_days = max(
            float(time_estimate.get("total_with_buffer_days", 0)) - float(base_days or 0),
            0,
        )
    doc.add_paragraph(f"Основное время: {base_days} дн.")
    if buffer_days:
        doc.add_paragraph(f"Запас ({time_estimate.get('buffer_percent', 30)}%): {buffer_days} дн.")
    doc.add_paragraph(
        f"Итого: {time_estimate.get('total_with_buffer_days', 0)} дн."
    )
    if time_estimate.get("is_fallback"):
        doc.add_paragraph(
            "Примечание: оценка рассчитана автоматически (нейросеть не заполнила детализацию)."
        )
    breakdown = time_estimate.get("breakdown") or []
    if breakdown:
        doc.add_paragraph("Детализация:")
        for row in breakdown:
            doc.add_paragraph(
                f"- {row.get('area', '—')}: {row.get('days', 0)} дн. "
                f"({row.get('complexity', '—')}) — {row.get('notes', '')}",
                style="List Bullet",
            )
