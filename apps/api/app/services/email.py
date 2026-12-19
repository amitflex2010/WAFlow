"""Outgoing email. Sending never fails the request that asked for it."""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("waflow.email")


def deliver(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def send(to: str, subject: str, body: str) -> None:
    """Run after the response is sent."""
    try:
        deliver(to, subject, body)
    except Exception as error:
        # Only the kind of failure: the message holds a link and the error may hold the address.
        logger.error("an email could not be sent", extra={"fields": {"error": type(error).__name__}})
