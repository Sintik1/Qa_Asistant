import csv
import json
import os
import re
import traceback

from core.csv_row_repair import is_valid_status, repair_csv_row


def get_fallback_test_cases():
    """Возвращает тестовые данные в случае ошибки парсинга."""
    return [
        {
            "Name": "Ошибка парсинга ответа ИИ",
            "Status": "Error",
            "Step": "Не удалось распарсить ответ от ИИ. Проверьте файл uploads/last_ai_response.txt для просмотра полного ответа. Убедитесь, что ИИ возвращает данные в формате CSV с заголовком: Name,Status,Step,Expected Result",
            "Expected Result": "Ответ должен быть в формате CSV с колонками: Name, Status, Step, Expected Result. Полный ответ ИИ сохранен в файл uploads/last_ai_response.txt для отладки.",
        }
    ]


def parse_csv_line_flexible(line):
    """Гибкий парсинг CSV строки с учетом кавычек и переносов строк."""
    row = []
    current_field = ""
    in_quotes = False
    i = 0

    while i < len(line):
        char = line[i]

        if char == '"':
            if in_quotes and i + 1 < len(line) and line[i + 1] == '"':
                # Экранированная кавычка
                current_field += '"'
                i += 2
                continue
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
            row.append(current_field.strip())
            current_field = ""
        else:
            current_field += char

        i += 1

    # Добавляем последнее поле
    if current_field or not row:
        row.append(current_field.strip())

    return row


def extract_test_cases_from_text(text):
    """Альтернативный метод извлечения тест-кейсов из текста."""
    test_cases = []

    try:
        lines = text.split("\n")
        current_test = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            test_name_match = re.search(r"(?:^\d+\.\s*|^[Тт]ест[-\s]*кейс[:\s]*|^[Nn]ame[:\s]*)(.+?)(?:$|,|;)", line)
            if test_name_match:
                if current_test and current_test.get("Name"):
                    test_cases.append(current_test)

                current_test = {
                    "Name": test_name_match.group(1).strip(),
                    "Status": "Approved",
                    "Step": "",
                    "Expected Result": "",
                }
            elif current_test:
                if re.search(r"(?:[Шш]аг|Step|Шаги)", line, re.IGNORECASE):
                    current_test["Step"] = line
                elif re.search(r"(?:[Оо]жидаемый\s+результат|Expected\s+Result|Ожидается)", line, re.IGNORECASE):
                    current_test["Expected Result"] = line
                elif re.match(r"^\d+[\.\)]\s+", line):
                    if current_test["Step"]:
                        current_test["Step"] += "\n" + line
                    else:
                        current_test["Step"] = line
                elif "проверить" in line.lower() or "открыть" in line.lower() or "ввести" in line.lower():
                    if current_test["Step"]:
                        current_test["Step"] += "\n" + line
                    else:
                        current_test["Step"] = line

        if current_test and current_test.get("Name"):
            test_cases.append(current_test)

        return test_cases

    except Exception as e:
        print(f"Ошибка при альтернативном извлечении тест-кейсов: {e}")
        return []


def parse_ai_response_to_test_cases(ai_response, *, upload_folder, debug_file_path=None):
    """Парсинг ответа от ИИ и преобразование в структурированные тест-кейсы."""
    test_cases = []

    if not ai_response:
        print("ОШИБКА: Ответ от ИИ пустой или None!")
        return get_fallback_test_cases()

    if not isinstance(ai_response, str):
        print(f"ОШИБКА: Ответ от ИИ не является строкой. Тип: {type(ai_response)}")
        ai_response = str(ai_response)

    # Сохраняем полный ответ ИИ в файл для отладки
    try:
        os.makedirs(upload_folder, exist_ok=True)

        debug_file = debug_file_path or os.path.join(upload_folder, "last_ai_response.txt")
        print(f"Пытаемся сохранить ответ ИИ в файл: {debug_file}")
        print(f"Абсолютный путь: {os.path.abspath(debug_file)}")
        print(f"Папка uploads существует: {os.path.exists(upload_folder)}")
        print(f"Папка uploads доступна для записи: {os.access(upload_folder, os.W_OK)}")

        with open(debug_file, "w", encoding="utf-8") as f:
            f.write("=" * 80 + "\n")
            f.write("ПОЛНЫЙ ОТВЕТ ОТ ИИ\n")
            f.write("=" * 80 + "\n\n")
            f.write(str(ai_response))
            f.write("\n\n" + "=" * 80 + "\n")

        if os.path.exists(debug_file):
            print(f"✓ Ответ ИИ успешно сохранен в файл: {debug_file}")
            print(f"Размер файла: {os.path.getsize(debug_file)} байт")
        else:
            print("✗ ОШИБКА: Файл не был создан после записи!")
    except Exception as e:
        print(f"✗ ОШИБКА: Не удалось сохранить ответ ИИ в файл: {e}")
        traceback.print_exc()

    print("=" * 80)
    print("ОТВЕТ ОТ ИИ (первые 1000 символов):")
    print(ai_response[:1000])
    print("=" * 80)

    try:
        cleaned_response = ai_response.strip()

        cleaned_response = re.sub(r"^.*?```(?:csv)?\s*\n", "", cleaned_response, flags=re.DOTALL | re.IGNORECASE)
        cleaned_response = re.sub(r"\n```.*?$", "", cleaned_response, flags=re.DOTALL)

        header_match = re.search(r"(Name[,\s]+Status[,\s]+Step[,\s]+Expected\s+Result)", cleaned_response, re.IGNORECASE)
        if header_match:
            cleaned_response = cleaned_response[header_match.start():]

        lines = cleaned_response.split("\n")

        header_line_idx = None
        for i, line in enumerate(lines):
            line_lower = line.lower().strip()
            if "name" in line_lower and ("status" in line_lower or "step" in line_lower):
                header_line_idx = i
                break

        if header_line_idx is None:
            print("CSV-заголовок не найден в ответе ИИ. Пытаемся извлечь кейсы из текста...")
            alt_cases = extract_test_cases_from_text(ai_response)
            if alt_cases:
                return alt_cases
            return get_fallback_test_cases()

        csv_lines = lines[header_line_idx:]

        for parse_method in ["standard", "flexible"]:
            try:
                if parse_method == "standard":
                    csv_reader = csv.reader(csv_lines, delimiter=",", quotechar='"', skipinitialspace=True)
                    rows = list(csv_reader)
                else:
                    rows = []
                    for line in csv_lines:
                        if not line.strip():
                            continue
                        row = parse_csv_line_flexible(line)
                        if row:
                            rows.append(row)

                if not rows:
                    continue

                header_row = rows[0] if rows else []
                data_start = 1

                header_lower = [cell.lower().strip() for cell in header_row]
                if "name" not in " ".join(header_lower):
                    for i, row in enumerate(rows):
                        row_lower = " ".join([str(cell).lower() for cell in row])
                        if "name" in row_lower and ("status" in row_lower or "step" in row_lower):
                            header_row = row
                            data_start = i + 1
                            break
                    else:
                        header_row = ["Name", "Status", "Step", "Expected Result"]
                        data_start = 0

                header_lower = [str(cell).lower().strip() for cell in header_row]
                name_idx = next((i for i, h in enumerate(header_lower) if "name" in h), 0)
                status_idx = next((i for i, h in enumerate(header_lower) if "status" in h), 1 if len(header_lower) > 1 else 0)
                step_idx = next((i for i, h in enumerate(header_lower) if "step" in h), 2 if len(header_lower) > 2 else 0)
                expected_idx = next((i for i, h in enumerate(header_lower) if "expected" in h or "result" in h), 3 if len(header_lower) > 3 else 0)

                for row_idx, row in enumerate(rows[data_start:], start=data_start):
                    if not row or len(row) == 0:
                        continue

                    row = repair_csv_row([str(cell).strip() if cell is not None else "" for cell in row])
                    if not any(cell for cell in row):
                        continue

                    row_text_lower = " ".join(row).lower()
                    if "name" in row_text_lower and "status" in row_text_lower and "expected" in row_text_lower:
                        continue

                    if row_idx == data_start:
                        print(f"Парсинг первой строки данных: {row}")
                        print(f"Индексы столбцов: name={name_idx}, status={status_idx}, step={step_idx}, expected={expected_idx}")
                        print(f"Длина строки: {len(row)}")

                    name = ""
                    status = "Approved"
                    step = ""
                    expected = ""

                    if len(row) >= 4:
                        name = row[0] if len(row) > 0 else ""
                        status = row[1] if len(row) > 1 and row[1] else "Approved"
                        if len(row) == 4:
                            step = row[2]
                            expected = row[3]
                        else:
                            step = ", ".join([part for part in row[2:-1] if part]).strip()
                            expected = row[-1]
                    else:
                        name = row[name_idx] if name_idx < len(row) and row[name_idx] else ""
                        status = row[status_idx] if status_idx < len(row) and row[status_idx] else "Approved"
                        step = row[step_idx] if step_idx < len(row) and row[step_idx] else ""
                        expected = row[expected_idx] if expected_idx < len(row) and row[expected_idx] else ""

                    if not is_valid_status(status):
                        name = f"{name}, {status}".strip(" ,") if name else status
                        status = "Approved"

                    name = name.strip("\"'")
                    status = status.strip("\"'") or "Approved"
                    if status.lower() in {"critical", "high", "medium", "low"}:
                        status = "Approved"
                    step = step.strip("\"'")
                    expected = expected.strip("\"'")
                    if step and not expected:
                        expected = "Соответствует требованиям документа."

                    if name and len(name) > 200 and (not step or not expected):
                        parts = [p.strip() for p in name.split(",") if p.strip()]
                        if len(parts) >= 4:
                            name = parts[0]
                            status = parts[1] if len(parts) > 1 else "Approved"
                            step = parts[2] if len(parts) > 2 else ""
                            expected = ", ".join(parts[3:]) if len(parts) > 3 else ""

                    if name:
                        test_case = {
                            "Name": str(name).strip(),
                            "Status": str(status).strip() if status else "Approved",
                            "Step": str(step).strip(),
                            "Expected Result": str(expected).strip(),
                        }
                        if len(test_cases) < 2:
                            print(f"Парсинг тест-кейса {len(test_cases) + 1}:")
                            print(f"  Name: '{test_case['Name'][:50]}...'")
                            print(f"  Status: '{test_case['Status']}'")
                            print(f"  Step: '{test_case['Step'][:50]}...'")
                            print(f"  Expected Result: '{test_case['Expected Result'][:50]}...'")
                        test_cases.append(test_case)

                if test_cases:
                    print(f"Успешно распарсено {len(test_cases)} тест-кейсов")
                    return test_cases

            except Exception as parse_error:
                print(f"Ошибка при парсинге методом {parse_method}: {parse_error}")
                continue

        if not test_cases:
            test_cases = extract_test_cases_from_text(ai_response)

        if not test_cases:
            print("Не удалось распарсить ответ ИИ. Используем fallback данные.")
            print(f"Полный ответ ИИ:\n{ai_response}")

        return test_cases if test_cases else get_fallback_test_cases()

    except Exception as e:
        print(f"Критическая ошибка при парсинге ответа ИИ: {e}")
        print(f"Ответ ИИ (полный):\n{ai_response}")
        traceback.print_exc()
        return get_fallback_test_cases()
