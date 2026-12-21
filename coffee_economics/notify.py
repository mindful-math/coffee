"""Optional SMTP delivery of one shared update to the configured Google Group."""

from email.message import EmailMessage
import json
import os
from pathlib import Path
import smtplib
import ssl

from coffee_economics.publish import newsletter


def draft(summary, group_email, sender=""):
    message = EmailMessage()
    message["To"] = group_email
    if sender:
        message["From"] = sender
    message["Subject"] = "Coffee Economics: " + summary["title"]
    message["Message-ID"] = f"<coffee-{summary['id']}@mindful-math.github.io>"
    message.set_content(newsletter(summary))
    return message


def notify(summary, output, group_email):
    """Send only when explicitly requested, configured, changed, and not sent before."""
    if summary["baseline"] or not (summary["new_coffees"] or summary["price_changes"]):
        print("No new coffees or price changes to email.")
        return False
    state_path = Path(output) / "notifications.json"
    sent = json.loads(state_path.read_text()) if state_path.exists() else []
    if summary["id"] in sent:
        print("This catalog update has already been emailed.")
        return False
    if group_email != "coffee-economics@googlegroups.com":
        raise ValueError("Email delivery requires group_email coffee-economics@googlegroups.com in coffee/config.json")
    required = ["COFFEE_SMTP_HOST", "COFFEE_SMTP_USER", "COFFEE_SMTP_PASSWORD", "COFFEE_SMTP_FROM"]
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        raise ValueError("SMTP delivery not configured: missing " + ", ".join(missing))
    message = draft(summary, group_email, os.environ["COFFEE_SMTP_FROM"])
    with smtplib.SMTP(os.environ["COFFEE_SMTP_HOST"], int(os.environ.get("COFFEE_SMTP_PORT", "587")), timeout=30) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(os.environ["COFFEE_SMTP_USER"], os.environ["COFFEE_SMTP_PASSWORD"])
        smtp.send_message(message)
    # Only mark an update delivered after the SMTP server accepts it. The group
    # can still moderate or reject posts; acceptance here is not inbox delivery.
    state_path.write_text(json.dumps(sent + [summary["id"]], indent=2) + "\n")
    print(f"Submitted update to {group_email}; group moderation and delivery rules apply.")
    return True
