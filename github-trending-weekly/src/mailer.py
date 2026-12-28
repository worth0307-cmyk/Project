"""SMTP email delivery supporting Gmail SSL (465) and STARTTLS (587)."""

from __future__ import annotations

from email.message import EmailMessage
from email.utils import formataddr, formatdate
import logging
import smtplib
import ssl

from .config import AppConfig

logger = logging.getLogger(__name__)


def build_email_message(
    *,
    config: AppConfig,
    subject: str,
    text_body: str,
    html_body: str,
) -> EmailMessage:
    """Build a multipart/alternative MIME email message."""
    if not config.smtp_user:
        raise ValueError("SMTP_USER is required to construct From header.")
    if not config.email_to:
        raise ValueError("At least one recipient must be configured in EMAIL_TO.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((config.email_from_name, config.smtp_user))
    msg["To"] = ", ".join(config.email_to)
    msg["Date"] = formatdate(localtime=True)

    msg.set_content(text_body, subtype="plain", charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")
    return msg


def send_email(
    *,
    config: AppConfig,
    subject: str,
    text_body: str,
    html_body: str,
    timeout: int = 30,
) -> None:
    """Send the digest email via SMTP to all configured recipients."""
    if not config.smtp_user or not config.smtp_password:
        raise RuntimeError(
            "Missing SMTP credentials: set SMTP_USER and SMTP_PASSWORD environment variables."
        )

    msg = build_email_message(
        config=config,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )

    context = ssl.create_default_context()
    if config.smtp_port == 465:
        with smtplib.SMTP_SSL(
            config.smtp_host, config.smtp_port, timeout=timeout, context=context
        ) as server:
            server.login(config.smtp_user, config.smtp_password)
            server.send_message(msg, from_addr=config.smtp_user, to_addrs=config.email_to)
    else:
        with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=timeout) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(config.smtp_user, config.smtp_password)
            server.send_message(msg, from_addr=config.smtp_user, to_addrs=config.email_to)

    logger.info("Email sent successfully to: %s", ", ".join(config.email_to))
