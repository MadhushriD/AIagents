
import os
import json
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

from form_filler_agent import (
    FORM_FILE,
    build_schema,
    fill_form,
    read_form
)

# ---------- ENVIRONMENT SETUP ----------

BASE_DIR = Path(__file__).parent

load_dotenv(BASE_DIR / ".env", override=True)

API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()

if not API_KEY:
    raise ValueError(
        "ANTHROPIC_API_KEY not found. Check your .env file."
    )

client = anthropic.Anthropic(api_key=API_KEY)

DATA_FILE = BASE_DIR / "student_messages.txt"

COLLECTOR_MODEL = "claude-haiku-5-5"
CHECKER_MODEL = "claude-sonnet-5-5"


# ---------- COMMON CLAUDE FUNCTION ----------

def ask_claude(model, system, prompt, schema):

    response = client.messages.create(
        model=model,
        max_tokens=4000,
        system=system,
        messages=[
            {"role": "user", "content": prompt}
        ],
        output_config={
            "effort": "low",
            "format": {
                "type": "json_schema",
                "schema": schema
            }
        }
    )

    if response.stop_reason == "refusal":
        return None

    result = "".join(
        block.text
        for block in response.content
        if block.type == "text"
    )

    return json.loads(result)


# ---------- AGENT 1: COLLECTOR ----------

def collector_agent(messages_text, fields):

    print("\n📥 COLLECTOR agent: reading the messages...")

    schema = {
        "type": "object",
        "properties": {
            "students": {
                "type": "array",
                "items": build_schema(fields)
            }
        },
        "required": ["students"],
        "additionalProperties": False
    }

    field_list = "\n".join(
        f"- {f['name']}: {f['label']}"
        for f in fields
    )

    result = ask_claude(
        model=COLLECTOR_MODEL,

        system=(
            "You collect registration details from messages. "
            "Create one record per student. "
            "Copy facts exactly. "
            "Use an empty string for missing information. "
            "Never invent details."
        ),

        prompt=(
            f"Form fields:\n{field_list}\n\n"
            f"Messages:\n<messages>\n{messages_text}\n</messages>"
        ),

        schema=schema
    )

    students = result["students"] if result else []

    print(f"   Found {len(students)} students.")

    return students


# ---------- AGENT 2: CHECKER ----------

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "ok": {
            "type": "boolean"
        },
        "problems": {
            "type": "array",
            "items": {
                "type": "string"
            }
        }
    },
    "required": ["ok", "problems"],
    "additionalProperties": False
}


def checker_agent(student):

    result = ask_claude(
        model=CHECKER_MODEL,

        system=(
            "You check hackathon registrations. "
            "Rules: full name, USN, email and phone are required. "
            "USN should look like 2BL22CS045. "
            "Email must look complete. "
            "Phone must contain 10 digits. "
            "Return ok=false if any rule fails. "
            "List each problem briefly."
        ),

        prompt=json.dumps(student),

        schema=CHECK_SCHEMA
    )

    return result or {
        "ok": False,
        "problems": ["Checker could not review this record."]
    }


# ---------- AGENT 3: FILLER ----------

def filler_agent(page, fields, student):

    print("   Opening registration form...")

    page.goto(FORM_FILE.as_uri())

    fill_form(page, fields, student)

    choice = input(
        "   Check the browser. Submit this form? (y/n): "
    ).strip().lower()

    if choice != "y":
        print("   Form submission cancelled.")
        return "skipped by human"

    print("\n🔎 Searching for Submit button...")

    button = page.locator("#submitBtn")

    if button.count() == 0:
        print("❌ Submit button not found!")
        return "failed: button not found"

    if not button.is_visible():

        print("❌ Submit button is hidden.")

        details = button.evaluate("""
            el => {
                let result = [];
                let current = el;

                while (current) {
                    const style = window.getComputedStyle(current);

                    result.push({
                        tag: current.tagName,
                        id: current.id,
                        className: String(current.className),
                        display: style.display,
                        visibility: style.visibility,
                        opacity: style.opacity
                    });

                    current = current.parentElement;
                }

                return result;
            }
        """)

        print("\n🔍 Visibility details:")

        for item in details:
            print(item)

        print("\nPlease fix the hidden element in registration_form.html.")

        return "failed: button hidden"

    if not button.is_enabled():
        print("❌ Submit button is disabled.")
        return "failed: button disabled"

    try:
        button.scroll_into_view_if_needed()
        button.click(timeout=10000)

        page.wait_for_timeout(1500)

        print("✅ Submit button clicked!")

        return "submitted"

    except Exception as e:

        print("❌ Could not submit the form:", e)

        return "failed: click error"


# ---------- MAIN PROGRAM ----------

def main():

    print(
        "=== Multi-Agent Form Team: "
        "Collector → Checker → Filler ==="
    )

    if not DATA_FILE.exists():
        print("ERROR: student_messages.txt not found!")
        return

    messages_text = DATA_FILE.read_text(
        encoding="utf-8"
    )

    report = []

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=False,
            slow_mo=120
        )

        try:

            page = browser.new_page()

            page.goto(FORM_FILE.as_uri())

            fields = read_form(page)

            # AGENT 1: COLLECTOR

            students = collector_agent(
                messages_text,
                fields
            )

            # AGENT 2: CHECKER
            # AGENT 3: FILLER

            for student in students:

                name = student.get(
                    "full_name",
                    "(no name)"
                )

                print(
                    f"\n🔍 CHECKER agent: reviewing {name}..."
                )

                check = checker_agent(student)

                if not check["ok"]:

                    print(
                        "   ❌ Problems found. "
                        "Form will not be filled:"
                    )

                    for problem in check["problems"]:
                        print(f"      - {problem}")

                    report.append((
                        name,
                        "needs fixing: " +
                        "; ".join(check["problems"])
                    ))

                    continue

                print("   ✅ Looks good.")

                print(
                    f"\n✍️ FILLER agent: filling the form for {name}..."
                )

                status = filler_agent(
                    page,
                    fields,
                    student
                )

                report.append((name, status))

        finally:
            browser.close()

    # FINAL REPORT

    print("\n" + "=" * 45)
    print("📋 FINAL REPORT")
    print("=" * 45)

    for name, status in report:
        print(f"{name:<25} {status}")

    print("=" * 45)


# ---------- ERROR HANDLING ----------

if __name__ == "__main__":

    try:
        main()

    except anthropic.AuthenticationError:
        print("\n❌ Authentication failed!")
        print("Check whether your Anthropic API key is valid.")

    except anthropic.APIStatusError as e:
        print(f"\n❌ Anthropic API error: {e.status_code}")
        print(e.message)

    except anthropic.APIConnectionError as e:
        print("\n❌ Connection error:", e)

    except Exception as e:
        print(f"\n❌ Program error: {e}")
