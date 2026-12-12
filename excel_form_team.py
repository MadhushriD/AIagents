import csv
import json
import sys
from pathlib import Path

import anthropic
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright

# Reuse the form reader and the three agents from the earlier demos
from form_filler_agent import FORM_FILE, read_form
from multi_agent_form_team import checker_agent, collector_agent, filler_agent

HERE = Path(__file__).parent
REPORT_FILE = HERE / "registration_report.csv"
BATCH_SIZE = 5  # send 5 rows to Claude at a time


# ---------- Step 1: read the file (normal Python, no AI needed) ----------
def read_csv(path):
    # utf-8-sig also handles CSV files saved by Excel as "CSV UTF-8"
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def read_excel(path):
    workbook = load_workbook(path, data_only=True)  # data_only: values, not formulas
    rows = list(workbook.active.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(h or "") for h in rows[0]]  # the first row holds the column names
    return [dict(zip(headers, row)) for row in rows[1:]]


def clean(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel may store a phone number as 9845012345.0
    return str(value).strip()


def read_data(path):
    if path.suffix.lower() == ".csv":
        rows = read_csv(path)
    elif path.suffix.lower() == ".xlsx":
        rows = read_excel(path)
    else:
        raise ValueError("Please use a .csv or .xlsx file.")

    rows = [{k: clean(v) for k, v in row.items() if k} for row in rows]
    return [row for row in rows if any(row.values())]  # skip blank rows


# ---------- Step 2: the agents do the rest ----------
def register_all(rows, report):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=120)
        page = browser.new_page()
        page.goto(FORM_FILE.as_uri())
        fields = read_form(page)

        for start in range(0, len(rows), BATCH_SIZE):
            batch = rows[start:start + BATCH_SIZE]
            # COLLECTOR matches the Excel columns to the form fields
            text = "\n".join(json.dumps(row, ensure_ascii=False) for row in batch)
            students = collector_agent(text, fields)
            if len(students) != len(batch):
                print(f"   Warning: {len(batch)} rows in the file but {len(students)} students found.")

            for student in students:
                name = student["full_name"] or "(no name)"

                print(f"\n🔍 CHECKER agent: reviewing {name}...")
                check = checker_agent(student)
                if not check["ok"]:
                    problems = "; ".join(check["problems"])
                    print(f"   ❌ Not filling the form: {problems}")
                    report.append([name, "needs fixing", problems])
                    continue

                print(f"✍️  FILLER agent: filling the form for {name}...")
                report.append([name, filler_agent(page, fields, student), ""])

        browser.close()


def save_report(report):
    print("\n📋 FINAL REPORT")
    for name, status, problems in report:
        print(f"   {name:<20} {status}  {problems}")
    try:
        with open(REPORT_FILE, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["Name", "Status", "Problems"])
            writer.writerows(report)
        print(f"\nSaved to {REPORT_FILE.name} (opens in Excel)")
    except PermissionError:
        print(f"\nCould not save: close {REPORT_FILE.name} in Excel and run again.")


def main():
    print("=== Excel/CSV → Registration Form ===")
    name = sys.argv[1] if len(sys.argv) > 1 else input("File name (Enter = students.xlsx): ")
    path = Path(name.strip().strip('"') or HERE / "students.xlsx")

    try:
        rows = read_data(path)
    except FileNotFoundError:
        print(f"File not found: {path}")
        return
    except UnicodeDecodeError:
        print("Cannot read this CSV. In Excel, save it as 'CSV UTF-8' and try again.")
        return
    except ValueError as e:
        print(e)
        return
    print(f"📊 Read {len(rows)} rows from {path.name}")

    report = []
    try:
        register_all(rows, report)
    except anthropic.AuthenticationError:
        print("Invalid API key. Check ANTHROPIC_API_KEY in your .env file.")
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        print(f"API problem: {e}")
    if report:
        save_report(report)


if __name__ == "__main__":
    main()
