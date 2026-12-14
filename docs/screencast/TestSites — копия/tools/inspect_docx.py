import json
import sys
from pathlib import Path

import docx  # python-docx


def main():
    if len(sys.argv) < 2:
        print("Usage: python tools/inspect_docx.py <path_to_docx>")
        return 2

    p = Path(sys.argv[1])
    if not p.exists():
        print(f"File not found: {p}")
        return 2

    d = docx.Document(str(p))
    print(f"Opened: {p}")
    print(f"Paragraphs: {len(d.paragraphs)}")
    print(f"Tables: {len(d.tables)}")
    print("-" * 80)

    # Show last few paragraphs before each table (best-effort)
    for ti, t in enumerate(d.tables, start=1):
        print(f"[TABLE {ti}] rows={len(t.rows)} cols={len(t.columns) if t.rows else 0}")
        # headers
        headers = []
        if t.rows:
            for cell in t.rows[0].cells:
                headers.append(" ".join((cell.text or "").split())[:80])
        print(f"  headers: {headers}")

        # first col values
        first_col = []
        for r in t.rows[1:]:
            if not r.cells:
                continue
            v = " ".join((r.cells[0].text or "").split())
            if v:
                first_col.append(v)
        first_col = list(dict.fromkeys(first_col))[:20]
        print(f"  first_col_sample(<=20): {first_col}")

        # sample first 3 data rows
        for ri, r in enumerate(t.rows[1:4], start=1):
            row = [" ".join((c.text or "").split()) for c in r.cells]
            row = [x[:120] for x in row]
            print(f"  row_{ri}: {row}")
        print("-" * 80)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

