
import os
import json
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError


# ==================================================
# 1. ENVIRONMENT SETUP
# ==================================================

BASE_DIR = Path(__file__).parent

load_dotenv(BASE_DIR / ".env", override=True)

API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()

if not API_KEY:
    raise ValueError("ANTHROPIC_API_KEY not found in .env")

client = anthropic.Anthropic(api_key=API_KEY)

MODEL = "claude-haiku-5-5"

FORM_FILE = BASE_DIR / "registration_form.html"


# ==================================================
# 2. READ FORM FIELDS
# ==================================================

READ_FIELDS_JS = """
() => {
    const fields = {};

    for (const el of document.querySelectorAll(
        "input[name], select[name], textarea[name]"
    )) {

        if (el.disabled || el.type === "submit" ||
            el.type === "button" || el.type === "hidden") {
            continue;
        }

        const name = el.name;

        if (fields[name]) {

            if (el.type === "radio" || el.type === "checkbox") {
                fields[name].options.push(el.value);
            }

            continue;
        }

        const label = el.id
            ? document.querySelector(`label[for="${el.id}"]`)
            : null;

        fields[name] = {
            name: name,
            label: label ? label.innerText.trim() : name,
            kind: el.tagName === "SELECT" ? "select" : el.type,
            options: el.tagName === "SELECT"
                ? [...el.options].map(o => o.value).filter(v => v)
                : (el.type === "radio" || el.type === "checkbox"
                    ? [el.value] : [])
        };
    }

    return Object.values(fields);
}
"""


def read_form(page):
    return page.evaluate(READ_FIELDS_JS)


# ==================================================
# 3. BUILD JSON SCHEMA
# ==================================================

def build_schema(fields):

    properties = {}

    for field in fields:

        if field["options"]:

            properties[field["name"]] = {
                "type": "string",
                "enum": field["options"] + [""]
            }

        else:

            properties[field["name"]] = {
                "type": "string",
                "description": field["label"]
            }

    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False
    }


# ==================================================
# 4. ASK CLAUDE TO UNDERSTAND STUDENT DETAILS
# ==================================================

def plan_answers(fields, student_info):

    field_list = "\n".join(
        f"- {f['name']}: {f['label']} ({f['kind']})"
        for f in fields
    )

    response = client.messages.create(

        model=MODEL,
        max_tokens=2000,

        system=(
            "You are a form filling assistant. "
            "Use only information provided by the student. "
            "Never invent information. "
            "Use empty strings for missing information. "
            "For dropdowns and radio buttons, select only "
            "valid provided options. "
            "For checkboxes, select a matching option only "
            "when clearly supported by the student's text."
        ),

        messages=[
            {
                "role": "user",
                "content": (
                    f"Form fields:\n{field_list}\n\n"
                    f"Student details:\n{student_info}"
                )
            }
        ],

        output_config={
            "effort": "low",
            "format": {
                "type": "json_schema",
                "schema": build_schema(fields)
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


# ==================================================
# 5. FILL THE FORM
# ==================================================

def fill_form(page, fields, answers):

    for field in fields:

        name = field["name"]
        value = answers.get(name, "")

        if not value:
            print(f"  - {field['label']}: Not provided")
            continue

        print(f"  - {field['label']}: {value}")

        locator = page.locator(f"[name='{name}']")

        if field["kind"] == "radio":

            option = page.locator(
                f"input[name='{name}'][value='{value}']"
            )

            if option.count() > 0:
                option.check()

        elif field["kind"] == "checkbox":

            option = page.locator(
                f"input[name='{name}'][value='{value}']"
            )

            if option.count() > 0:
                option.check()

        elif field["kind"] == "select":

            locator.select_option(value)

        else:

            locator.first.fill(value)


# ==================================================
# 6. READ STUDENT INFORMATION
# ==================================================

def read_student_info():

    print("Paste student details below.")
    print("Type END on a new line when finished:\n")

    lines = []

    while True:

        line = input()

        if line.strip().upper() == "END":
            break

        lines.append(line)

    return "\n".join(lines).strip()


# ==================================================
# 7. SAFE FORM SUBMISSION
# ==================================================

def submit_form(page):

    print("\n🔎 Searching for Submit button...")

    submit_button = page.locator(
        "button[type='submit'], input[type='submit']"
    ).first

    if submit_button.count() == 0:

        print("❌ Submit button not found!")
        return False

    try:

        if not submit_button.is_visible():

            print("❌ Submit button exists but is hidden.")
            print("Please check registration_form.html and its CSS.")
            return False

        if not submit_button.is_enabled():

            print("❌ Submit button is disabled.")
            return False

        submit_button.scroll_into_view_if_needed()

        submit_button.click(timeout=10000)

        print("✅ Submit button clicked.")

        try:
            page.wait_for_load_state(
                "domcontentloaded",
                timeout=5000
            )
        except PlaywrightTimeoutError:
            pass

        print("✅ Form submission action completed.")

        return True

    except PlaywrightTimeoutError:

        print("❌ Submit button could not be clicked.")
        print("Check whether another element is covering it.")

        return False


# ==================================================
# 8. MAIN PROGRAM
# ==================================================

def main():

    print("=" * 50)
    print("       AI FORM FILLER AGENT")
    print("=" * 50)

    if not FORM_FILE.exists():

        print("❌ registration_form.html not found!")
        return

    student_info = read_student_info()

    if not student_info:

        print("No student information entered.")
        return

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=False,
            slow_mo=150
        )

        try:

            page = browser.new_page()

            page.goto(FORM_FILE.as_uri())

            print("\n👀 Reading registration form...")

            fields = read_form(page)

            if not fields:

                print("❌ No form fields found!")
                return

            print(
                f"✅ Found {len(fields)} fields:"
            )

            for field in fields:
                print("  -", field["name"])

            print("\n🧠 Asking Claude to process details...")

            answers = plan_answers(
                fields,
                student_info
            )

            if answers is None:

                print("Claude declined the request.")
                return

            print("\n✍️ Filling registration form...")

            fill_form(
                page,
                fields,
                answers
            )

            print("\n" + "=" * 50)
            print("FORM FILLING COMPLETED")
            print("=" * 50)

            choice = input(
                "\nReview the browser. Submit form? (y/n): "
            ).strip().lower()

            if choice == "y":

                submit_form(page)

            else:

                print("❌ Form not submitted.")

            input("\nPress Enter to close browser...")

        except anthropic.AuthenticationError:

            print("\n❌ Invalid Anthropic API key.")

        except anthropic.APIStatusError as e:

            print(f"\n❌ API Error: {e.status_code}")
            print(e.message)

        except anthropic.APIConnectionError as e:

            print("\n❌ Connection error:", e)

        except Exception as e:

            print("\n❌ Program error:", e)

        finally:

            browser.close()


# ==================================================
# 9. RUN
# ==================================================

if __name__ == "__main__":
    main()
