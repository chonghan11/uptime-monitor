"""Alerts always go to the log, and also by email when SMTP_HOST is set."""
import logging
import os
import smtplib
from email.message import EmailMessage

log = logging.getLogger("alerts")


def send(subject: str, body: str) -> None:
    log.warning("ALERT %s | %s", subject, body)
    host = os.environ.get("SMTP_HOST")
    if not host:
        return
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = os.environ["ALERT_FROM"]
        msg["To"] = os.environ["ALERT_TO"]
        msg.set_content(body)
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=10) as smtp:
            smtp.starttls()
            if os.environ.get("SMTP_USER"):
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(msg)
    except Exception:
        # A broken mail server must not stop the monitoring itself.
        log.exception("could not send alert email")
