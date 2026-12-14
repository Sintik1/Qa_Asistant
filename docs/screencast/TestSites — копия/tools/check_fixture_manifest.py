import json
import os
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    manifest_path = root / "tests" / "fixtures" / "manifest.json"
    docs_dir = root / "tests" / "fixtures" / "docs"

    if not manifest_path.exists():
        print(f"[ERROR] Manifest not found: {manifest_path}")
        raise SystemExit(1)

    with manifest_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    fixtures = data.get("fixtures", [])
    if not isinstance(fixtures, list) or not fixtures:
        print("[ERROR] 'fixtures' must be a non-empty list in manifest.json")
        raise SystemExit(1)

    required_expected_keys = {"min_test_cases", "required_columns"}
    missing_files = []
    schema_errors = []

    for idx, item in enumerate(fixtures, start=1):
        fid = item.get("id", f"fixture_{idx}")
        file_name = item.get("file_name")
        expected = item.get("expected", {})

        if not file_name:
            schema_errors.append(f"{fid}: missing file_name")
        else:
            file_path = docs_dir / file_name
            if not file_path.exists():
                missing_files.append(str(file_path))

        if not isinstance(expected, dict):
            schema_errors.append(f"{fid}: expected must be object")
        else:
            missing = [k for k in required_expected_keys if k not in expected]
            if missing:
                schema_errors.append(f"{fid}: expected missing keys: {', '.join(missing)}")

    if schema_errors:
        print("[ERROR] Manifest schema errors:")
        for err in schema_errors:
            print(f" - {err}")
        raise SystemExit(1)

    if missing_files:
        print("[WARN] Some fixture files are missing in tests/fixtures/docs:")
        for p in missing_files:
            print(f" - {p}")
        print("[WARN] Add files before running full regression.")
    else:
        print("[OK] All fixture files from manifest exist.")

    print(f"[OK] Manifest parsed: {len(fixtures)} fixtures")


if __name__ == "__main__":
    main()
