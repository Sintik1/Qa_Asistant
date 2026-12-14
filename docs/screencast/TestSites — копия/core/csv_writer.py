from io import BytesIO, StringIO
import csv

import pandas as pd

from core.csv_row_repair import normalize_csv_field_value


def generate_csv(test_cases):
    """Генерация CSV файла из тест-кейсов с UTF-8 кодировкой и правильным распределением по столбцам."""
    try:
        def split_case_rows(step_text, expected_text):
            """Разбивает многострочный Step на отдельные строки CSV внутри одного кейса."""
            step_text = str(step_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
            expected_text = str(expected_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()

            step_lines = [line.strip() for line in step_text.split("\n") if line.strip()]
            expected_lines = [line.strip() for line in expected_text.split("\n") if line.strip()]

            if not step_lines:
                return [(step_text, expected_text)]

            if len(step_lines) > 1 and len(expected_lines) == len(step_lines):
                return list(zip(step_lines, expected_lines))

            rows = []
            for idx, step_line in enumerate(step_lines):
                rows.append((step_line, expected_text if idx == 0 else ""))
            return rows

        normalized_cases = []
        for case in test_cases:
            name = normalize_csv_field_value(case.get("Name", ""))
            status = normalize_csv_field_value(case.get("Status", "Approved")) or "Approved"
            step = normalize_csv_field_value(case.get("Step", ""))
            expected = normalize_csv_field_value(case.get("Expected Result", ""))

            for step_part, expected_part in split_case_rows(step, expected):
                normalized_cases.append(
                    {
                        "Name": name,
                        "Status": status if status else "Approved",
                        "Step": step_part,
                        "Expected Result": expected_part,
                    }
                )

        _df = pd.DataFrame(normalized_cases, columns=["Name", "Status", "Step", "Expected Result"])

        delimiter = ";"
        buffer = StringIO()
        writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)

        writer.writerow(["Name", "Status", "Step", "Expected Result"])

        grouped_cases = []
        current_group = None

        for case in normalized_cases:
            name = case["Name"]
            status = case["Status"]

            if current_group is None or current_group["Name"] != name or current_group["Status"] != status:
                current_group = {"Name": name, "Status": status, "cases": []}
                grouped_cases.append(current_group)

            current_group["cases"].append({"Step": case["Step"], "Expected Result": case["Expected Result"]})

        for group in grouped_cases:
            if not group["cases"]:
                continue
            first_case = group["cases"][0]
            writer.writerow([group["Name"], group["Status"], first_case["Step"], first_case["Expected Result"]])
            for case in group["cases"][1:]:
                writer.writerow(["", "", case["Step"], case["Expected Result"]])

        output = BytesIO()
        output.write("\ufeff".encode("utf-8"))
        output.write(buffer.getvalue().encode("utf-8"))
        output.seek(0)
        csv_data = output.getvalue()

        print(f"Сгенерирован CSV файл: {len(normalized_cases)} тест-кейсов, размер: {len(csv_data)} байт")
        print(f"Первые 200 байт CSV: {csv_data[:200]}")
        return csv_data
    except Exception as e:
        print(f"Ошибка при генерации CSV: {e}")
        import traceback

        traceback.print_exc()
        output = BytesIO()
        output.write("\ufeff".encode("utf-8"))
        delimiter = ";"
        output.write(f"Name{delimiter}Status{delimiter}Step{delimiter}Expected Result\n".encode("utf-8"))
        for case in test_cases:
            name = str(case.get("Name", "")).replace(";", ",").replace('"', "'")
            status = str(case.get("Status", "Approved")).replace(";", ",").replace('"', "'")
            step = str(case.get("Step", "")).replace(";", ",").replace('"', "'").replace("\n", " ")
            expected = str(case.get("Expected Result", "")).replace(";", ",").replace('"', "'").replace("\n", " ")
            output.write(f'"{name}"{delimiter}"{status}"{delimiter}"{step}"{delimiter}"{expected}"\n'.encode("utf-8"))
        output.seek(0)
        return output.getvalue()
