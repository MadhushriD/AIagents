
"""
BLDEA EMAIL FORM AGENT

Gmail -> Excel/CSV -> Collector -> Checker -> Filler
-> Report -> Gmail Reply

Features:
- Monitors Gmail every 30 seconds.
- Accepts Excel and CSV attachments.
- Allows your own Gmail and approved external senders.
- Ignores old emails.
- Ignores emails sent by this agent.
- Asks permission before registration.
- Asks permission before sending reports.
- Reconnects when Gmail disconnects.
"""

import email
import imaplib
import smtplib
import time

from email.message import EmailMessage
from email.header import decode_header, make_header
from email.utils import parseaddr
from pathlib import Path

import anthropic

# Import only settings, not the problematic functions.
from reply_agent import (
    GMAIL_ADDRESS,
    GMAIL_APP_PASSWORD,
    KEYWORD
)

from excel_form_team import (
    REPORT_FILE,
    read_data,
    register_all,
    save_report
)


# ==========================================
# SETTINGS
# ==========================================

HERE = Path(__file__).parent
DOWNLOADS = HERE / "email_files"

CHECK_EVERY = 30
MAX_SIZE = 2 * 1024 * 1024

ALLOW_SELF = True
ALLOW_OTHERS = True

# Add trusted email addresses here.
# Empty list means anyone can send files.
ALLOWED_SENDERS = []


# ==========================================
# DECODE EMAIL TEXT
# ==========================================

def decode(value):

    if not value:
        return ""

    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return str(value)


# ==========================================
# GMAIL CONNECTION
# ==========================================

def connect_imap():

    imap = imaplib.IMAP4_SSL(
        "imap.gmail.com",
        993,
        timeout=30
    )

    imap.login(
        GMAIL_ADDRESS,
        GMAIL_APP_PASSWORD
    )

    return imap


# ==========================================
# GET START UID
# ==========================================

def get_start_uid():

    imap = None

    try:

        imap = connect_imap()

        status, _ = imap.select(
            "INBOX",
            readonly=True
        )

        if status != "OK":
            raise RuntimeError("Could not open Gmail inbox.")

        status, data = imap.uid(
            "search",
            None,
            "ALL"
        )

        if status != "OK":
            raise RuntimeError("Could not search Gmail.")

        uids = data[0].split()

        if not uids:
            return 1

        latest_uid = max(int(uid) for uid in uids)

        return latest_uid + 1

    finally:

        if imap is not None:
            try:
                imap.logout()
            except Exception:
                pass


# ==========================================
# CHECK SENDER
# ==========================================

def sender_allowed(sender):

    sender = sender.lower().strip()

    own_email = (GMAIL_ADDRESS or "").lower().strip()

    if sender == own_email:
        return ALLOW_SELF

    if not ALLOW_OTHERS:
        return False

    if ALLOWED_SENDERS:

        allowed = [
            address.lower().strip()
            for address in ALLOWED_SENDERS
        ]

        return sender in allowed

    return True


# ==========================================
# SKIP EMAIL VALIDATION
# ==========================================

def email_should_skip(msg, sender, subject):

    # Ignore emails sent by our own agent.
    if msg.get("X-Sent-By") == "BLDEAAgent":
        return True

    # Ignore emails without the required keyword.
    if KEYWORD.lower() not in subject.lower():
        return True

    # Check sender.
    if not sender_allowed(sender):
        print(f"Sender not allowed: {sender}")
        return True

    return False


# ==========================================
# SAVE EXCEL / CSV ATTACHMENT
# ==========================================

def save_attachment(msg, uid):

    for part in msg.walk():

        if part.get_content_maintype() == "multipart":
            continue

        filename = part.get_filename()

        if not filename:
            continue

        filename = Path(decode(filename)).name

        extension = Path(filename).suffix.lower()

        if extension not in [".xlsx", ".csv"]:
            continue

        data = part.get_payload(decode=True) or b""

        if not data:
            print("Attachment is empty.")
            continue

        if len(data) > MAX_SIZE:
            print("Attachment exceeds 2 MB.")
            continue

        DOWNLOADS.mkdir(
            parents=True,
            exist_ok=True
        )

        path = DOWNLOADS / f"{uid}_{filename}"

        path.write_bytes(data)

        print(f"Attachment downloaded: {path.name}")

        return path

    return None


# ==========================================
# SEND REPORT
# ==========================================

def send_report(to, subject, report, message_id):

    if not REPORT_FILE.exists():

        print("Report file not found.")

        return

    lines = []

    for name, status, problems in report:

        lines.append(
            f"{name}: {status} {problems}".strip()
        )

    body = (
        "Hello,\n\n"
        "Your student registration file has been processed.\n\n"
        "Registration Results:\n\n"
        + "\n".join(lines)
        + "\n\n"
        "Please find the complete CSV report attached.\n\n"
        "-- BLDEA Form Agent"
    )

    reply = EmailMessage()

    reply["From"] = GMAIL_ADDRESS
    reply["To"] = to
    reply["Subject"] = f"Re: {subject}"

    if message_id:

        reply["In-Reply-To"] = message_id
        reply["References"] = message_id

    # Prevent the agent from processing its own reply.
    reply["X-Sent-By"] = "BLDEAAgent"

    reply.set_content(body)

    reply.add_attachment(
        REPORT_FILE.read_bytes(),
        maintype="text",
        subtype="csv",
        filename=REPORT_FILE.name
    )

    with smtplib.SMTP_SSL(
        "smtp.gmail.com",
        465,
        timeout=30
    ) as smtp:

        smtp.login(
            GMAIL_ADDRESS,
            GMAIL_APP_PASSWORD
        )

        smtp.send_message(reply)

    print("Report sent successfully!")


# ==========================================
# PROCESS EMAIL
# ==========================================

def handle(msg, uid):

    sender = parseaddr(
        msg.get("From", "")
    )[1].lower().strip()

    subject = decode(
        msg.get("Subject")
    )

    if email_should_skip(msg, sender, subject):

        print(f"Skipped email from {sender}")

        return

    print("\n================================")
    print("NEW BLDEA REGISTRATION EMAIL")
    print("================================")

    print("Sender:", sender)
    print("Subject:", subject)

    # Download attachment.
    path = save_attachment(msg, uid)

    if not path:

        print("No Excel or CSV attachment found.")

        return

    # Read student information.
    try:

        rows = read_data(path)

    except Exception as e:

        print("File reading error:", e)

        return

    print(f"\nStudents found: {len(rows)}")

    if not rows:

        print("No student records found.")

        return

    # Ask permission.
    approval = input(
        "\nRegister these students? (y/n): "
    ).strip().lower()

    if approval != "y":

        print("Registration cancelled.")

        return

    # Run agents.
    report = []

    try:

        print("\nStarting Collector Agent...")

        register_all(rows, report)

    except anthropic.APIError as e:

        print("Anthropic API error:", e)

        raise

    except Exception as e:

        print("Registration error:", e)

        return

    if not report:

        print("No registration results.")

        return

    # Save report.
    try:

        save_report(report)

        print("\nRegistration completed.")

        print("Report:", REPORT_FILE)

    except Exception as e:

        print("Report saving error:", e)

        return

    # Ask before sending email.
    send_approval = input(
        f"\nSend report to {sender}? (y/n): "
    ).strip().lower()

    if send_approval == "y":

        try:

            send_report(
                sender,
                subject,
                report,
                msg.get("Message-ID")
            )

        except Exception as e:

            print("Report email error:", e)

    else:

        print("Report email cancelled.")


# ==========================================
# CHECK INBOX
# ==========================================

def check_inbox(start_uid, handled):

    imap = None

    try:

        # Connect again for every inbox check.
        imap = connect_imap()

        status, _ = imap.select(
            "INBOX",
            readonly=True
        )

        if status != "OK":

            print("Could not open inbox.")

            return

        status, data = imap.uid(
            "search",
            None,
            f"UID {start_uid}:*",
            "SUBJECT",
            KEYWORD
        )

        if status != "OK":

            print("Inbox search failed.")

            return

        uids = data[0].split()

        for uid in uids:

            uid_text = uid.decode()

            if int(uid_text) < start_uid:
                continue

            if uid_text in handled:
                continue

            status, parts = imap.uid(
                "fetch",
                uid,
                "(BODY.PEEK[])"
            )

            if (
                status != "OK"
                or not parts
                or not isinstance(parts[0], tuple)
            ):

                print(f"Could not fetch UID {uid_text}")

                continue

            msg = email.message_from_bytes(
                parts[0][1]
            )

            subject = decode(
                msg.get("Subject")
            )

            if KEYWORD.lower() not in subject.lower():
                continue

            # Process the email.
            # If an unexpected error occurs, it can be retried.
            handle(msg, uid_text)

            handled.add(uid_text)

    finally:

        if imap is not None:

            try:
                imap.logout()
            except Exception:
                pass


# ==========================================
# MAIN
# ==========================================

def main():

    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:

        print("Gmail credentials missing.")

        print("Check your .env file.")

        return

    if not KEYWORD:

        print("Email keyword is missing.")

        return

    try:

        start_uid = get_start_uid()

    except Exception as e:

        print("Initial Gmail connection failed:", e)

        return

    handled = set()

    print("\n====================================")
    print("BLDEA EMAIL FORM AGENT STARTED")
    print("====================================")

    print("Gmail:", GMAIL_ADDRESS)

    print("Keyword:", KEYWORD)

    print("Check interval:", CHECK_EVERY, "seconds")

    print("\nWorkflow:")

    print("Gmail")
    print("  |")
    print("Excel / CSV Attachment")
    print("  |")
    print("Collector Agent")
    print("  |")
    print("Checker Agent")
    print("  |")
    print("Filler Agent")
    print("  |")
    print("Registration Report")
    print("  |")
    print("Gmail Reply")

    print("\nPress Ctrl+C to stop.\n")

    while True:

        try:

            check_inbox(
                start_uid,
                handled
            )

        except (
            imaplib.IMAP4.error,
            smtplib.SMTPException,
            OSError
        ) as e:

            print("\nGmail connection problem:", e)

            print("Retrying after 30 seconds...")

        except anthropic.APIError as e:

            print("\nAnthropic API error:", e)

            print("Check your API key and model.")

        except Exception as e:

            print("\nUnexpected error:", e)

        try:

            time.sleep(CHECK_EVERY)

        except KeyboardInterrupt:

            break

    print("\nBLDEA Email Form Agent stopped.")


# ==========================================
# START
# ==========================================

if __name__ == "__main__":

    try:

        main()

    except KeyboardInterrupt:

        print("\nAgent stopped by user.")
