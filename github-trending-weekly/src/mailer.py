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


def _deliver_via_smtp(
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    msg: EmailMessage,
    recipients: list[str],
    timeout: int,
) -> None:
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=timeout, context=context) as server:
            server.ehlo()
            server.login(user, password)
            server.send_message(msg, from_addr=user, to_addrs=recipients)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(user, password)
            server.send_message(msg, from_addr=user, to_addrs=recipients)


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

    try:
        try:
            _deliver_via_smtp(
                host=config.smtp_host,
                port=config.smtp_port,
                user=config.smtp_user,
                password=config.smtp_password,
                msg=msg,
                recipients=config.email_to,
                timeout=timeout,
            )
        except smtplib.SMTPServerDisconnected:
            if config.smtp_port == 465:
                logger.warning(
                    "SMTP SSL (465) disconnected unexpectedly; retrying via STARTTLS (587)..."
                )
                _deliver_via_smtp(
                    host=config.smtp_host,
                    port=587,
                    user=config.smtp_user,
                    password=config.smtp_password,
                    msg=msg,
                    recipients=config.email_to,
                    timeout=timeout,
                )
            else:
                raise
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "SMTP authentication failed. Please verify that SMTP_USER is a single valid Gmail "
            "address and SMTP_PASSWORD is its 16-character Google App Password (not your regular "
            f"account password). Server response: {exc.smtp_code} {exc.smtp_error!r}"
        ) from exc

    logger.info("Email sent successfully to: %s", ", ".join(config.email_to))
