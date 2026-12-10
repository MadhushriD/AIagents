
import os
import re
import time
import smtplib

from pathlib import Path
from email.message import EmailMessage
from dotenv import load_dotenv
from google import genai
from google.genai import types


# ==========================================
# 1. LOAD ENVIRONMENT VARIABLES
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH, override=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY missing in .env file")

if not GMAIL_ADDRESS:
    raise ValueError("GMAIL_ADDRESS missing in .env file")

if not GMAIL_APP_PASSWORD:
    raise ValueError("GMAIL_APP_PASSWORD missing in .env file")

# Gmail app passwords are sometimes displayed with spaces
GMAIL_APP_PASSWORD = GMAIL_APP_PASSWORD.replace(" ", "")


# ==========================================
# 2. GEMINI CONFIGURATION
# ==========================================

client = genai.Client(api_key=GEMINI_API_KEY)

MODEL = "gemini-3.8-flash"

SYSTEM_PROMPT = """
You are a helpful AI Email Assistant.

Your job is to help the user compose and send emails.

RULES:

1. Understand the user's email request.
2. Generate a meaningful subject.
3. Write a short, polite and professional email.
4. Never invent a recipient email address.
5. If the recipient address is missing, ask the user.
6. Use the send_email function when an email is ready.
7. The send_email function will show the preview and
   request approval before sending.
8. Never claim an email was sent unless the tool confirms it.
9. If the user cancels, clearly say the email was not sent.
10. Do not send emails for requests that are not email requests.
11. You can answer normal questions without sending emails.
"""


# ==========================================
# 3. DEFINE GEMINI FUNCTION
# ==========================================

SEND_EMAIL_TOOL = types.Tool(
    function_declarations=[
        types.FunctionDeclaration(
            name="send_email",
            description=(
                "Prepare and send an email through Gmail. "
                "Always call this when the user requests an email. "
                "The function displays a preview and asks for "
                "user approval before sending."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "to": types.Schema(
                        type=types.Type.STRING,
                        description="Recipient email address"
                    ),
                    "subject": types.Schema(
                        type=types.Type.STRING,
                        description="Email subject"
                    ),
                    "body": types.Schema(
                        type=types.Type.STRING,
                        description="Email body"
                    )
                },
                required=["to", "subject", "body"]
            )
        )
    ]
)


# ==========================================
# 4. EMAIL SENDING FUNCTION
# ==========================================

def send_email(to, subject, body):

    # Validate recipient email
    to = to.strip()

    if not re.fullmatch(
        r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
        r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
        r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+",
        to
    ):
        return "FAILED: Invalid recipient email address."

    # Display email preview
    print("\n")
    print("=" * 45)
    print("             EMAIL PREVIEW")
    print("=" * 45)

    print(f"To      : {to}")
    print(f"Subject : {subject}")
    print("\nMessage:")
    print(body)

    print("=" * 45)

    # Ask user approval
    approval = input(
        "\nDo you want to send this email? (y/n): "
    ).strip().lower()

    if approval != "y":
        return "CANCELLED: User did not approve the email. Nothing was sent."

    # Create email
    msg = EmailMessage()

    msg["From"] = GMAIL_ADDRESS
    msg["To"] = to
    msg["Subject"] = subject

    msg.set_content(body)

    # Send through Gmail SMTP
    try:
        with smtplib.SMTP_SSL(
            "smtp.gmail.com",
            465,
            timeout=30
        ) as smtp:

            smtp.login(
                GMAIL_ADDRESS,
                GMAIL_APP_PASSWORD
            )

            smtp.send_message(msg)

        print("\nEmail successfully sent!")

        return f"SUCCESS: Email sent successfully to {to}."

    except Exception as e:

        print("\nEmail sending failed:", e)

        return f"FAILED: Gmail could not send the email: {e}"


# ==========================================
# 5. GEMINI API RETRY FUNCTION
# ==========================================

def send_with_retry(chat, message):

    for attempt in range(3):

        try:
            return chat.send_message(message)

        except Exception as e:

            error = str(e)

            temporary_error = any(
                code in error
                for code in ["429", "500", "502", "503", "504"]
            )

            if temporary_error and attempt < 2:

                wait_time = 5 * (attempt + 1)

                print(
                    f"\nGemini is temporarily busy. "
                    f"Retrying in {wait_time} seconds..."
                )

                time.sleep(wait_time)

            else:
                raise


# ==========================================
# 6. GEMINI AGENT LOOP
# ==========================================

def run_agent(chat, user_input):

    response = send_with_retry(chat, user_input)

    # Process Gemini function calls
    while True:

        candidate = response.candidates[0]

        parts = candidate.content.parts

        function_calls = [
            part.function_call
            for part in parts
            if part.function_call is not None
        ]

        if not function_calls:
            break

        function_responses = []

        for function_call in function_calls:

            if function_call.name == "send_email":

                print("\nGemini is preparing your email...")

                try:

                    arguments = dict(function_call.args)

                    result = send_email(
                        to=arguments["to"],
                        subject=arguments["subject"],
                        body=arguments["body"]
                    )

                except Exception as e:

                    result = f"Email tool failed: {e}"

            else:

                result = "Unknown function requested."

            # Return tool result to Gemini
            function_responses.append(
                types.Part.from_function_response(
                    name=function_call.name,
                    response={
                        "result": result
                    }
                )
            )

        # Gemini continues after receiving function results
        response = send_with_retry(
            chat,
            function_responses
        )

    return response.text or "Request completed."


# ==========================================
# 7. MAIN PROGRAM
# ==========================================

def main():

    print("\n" + "=" * 45)
    print("          GEMINI EMAIL AGENT")
    print("=" * 45)

    # Create Gemini chat
    chat = client.chats.create(
        model=MODEL,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[SEND_EMAIL_TOOL],
            temperature=0.3,
            max_output_tokens=2000
        )
    )

    print("\nGemini Email Agent is ready!")

    print("\nExample commands:")

    print(
        "1. Send an email to friend@gmail.com "
        "saying hello."
    )

    print(
        "2. Send a professional email requesting "
        "leave for tomorrow."
    )

    print(
        "3. Write an email thanking my teacher."
    )

    print("\nType 'exit' to stop.\n")

    while True:

        try:

            user_input = input("You: ").strip()

            if not user_input:
                continue

            if user_input.lower() in ["exit", "quit"]:

                print("\nGoodbye! Email Agent stopped.")
                break

            try:

                reply = run_agent(
                    chat,
                    user_input
                )

                print("\nGemini:", reply)
                print()

            except Exception as e:

                print("\nGemini API error:", e)
                print("Please check your API key, model and internet connection.\n")

        except KeyboardInterrupt:

            print("\n\nAgent stopped.")
            break


# ==========================================
# 8. START APPLICATION
# ==========================================

if __name__ == "__main__":

    try:
        main()

    except Exception as e:

        print("\nApplication startup failed:", e)
