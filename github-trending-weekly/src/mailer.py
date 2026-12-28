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


def _smtp_authenticate(
    server: smtplib.SMTP,
    user: str,
    password: str,
    *,
    initial_response_ok: bool = True,
) -> None:
    """Authenticate without letting smtplib.login() mask 535/534 errors behind a second AUTH disconnect."""
    advertised = server.esmtp_features.get("auth", "").upper().split()
    server.user = user
    server.password = password

    if "PLAIN" in advertised:
        server.auth("PLAIN", server.auth_plain, initial_response_ok=initial_response_ok)
        return
    if "LOGIN" in advertised:
        server.auth("LOGIN", server.auth_login, initial_response_ok=initial_response_ok)
        return
    server.login(user, password, initial_response_ok=initial_response_ok)


def _deliver_via_smtp(
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    msg: EmailMessage,
    recipients: list[str],
    timeout: int,
    initial_response_ok: bool = True,
) -> None:
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=timeout, context=context) as server:
            server.ehlo()
            logger.info(
                "SMTP connected (%s:%d), advertised AUTH: %s",
                host,
                port,
                server.esmtp_features.get("auth", "(none)"),
            )
            _smtp_authenticate(server, user, password, initial_response_ok=initial_response_ok)
            server.send_message(msg, from_addr=user, to_addrs=recipients)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            logger.info(
                "SMTP STARTTLS connected (%s:%d), advertised AUTH: %s",
                host,
                port,
                server.esmtp_features.get("auth", "(none)"),
            )
            _smtp_authenticate(server, user, password, initial_response_ok=initial_response_ok)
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

    user_domain = config.smtp_user.split("@")[-1] if "@" in config.smtp_user else "(invalid)"
    is_gmail_app_pw_shape = (
        len(config.smtp_password) == 16
        and config.smtp_password.isascii()
        and config.smtp_password.isalpha()
        and config.smtp_password.islower()
    )
    logger.info(
        "SMTP auth check: host=%s, port=%d, sender_domain=%s, password_len=%d, gmail_app_password_format=%s",
        config.smtp_host,
        config.smtp_port,
        user_domain,
        len(config.smtp_password),
        is_gmail_app_pw_shape,
    )

    msg = build_email_message(
        config=config,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )

    attempts: list[tuple[int, bool]] = [(config.smtp_port, True)]
    if config.smtp_port == 465:
        attempts.append((587, False))
    else:
        attempts.append((config.smtp_port, False))

    last_disconnect: Exception | None = None
    try:
        for idx, (port, initial_ok) in enumerate(attempts):
            try:
                _deliver_via_smtp(
                    host=config.smtp_host,
                    port=port,
                    user=config.smtp_user,
                    password=config.smtp_password,
                    msg=msg,
                    recipients=config.email_to,
                    timeout=timeout,
                    initial_response_ok=initial_ok,
                )
                last_disconnect = None
                break
            except smtplib.SMTPServerDisconnected as exc:
                last_disconnect = exc
                if idx + 1 < len(attempts):
                    next_port, next_init = attempts[idx + 1]
                    logger.warning(
                        "SMTP (%d, initial_response_ok=%s) disconnected; retrying via port %d (initial_response_ok=%s)...",
                        port,
                        initial_ok,
                        next_port,
                        next_init,
                    )
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError(
            "SMTP authentication failed. Please verify that SMTP_USER is a single valid Gmail "
            "address and SMTP_PASSWORD is its 16-character Google App Password (not your regular "
            f"account password). Server response: {exc.smtp_code} {exc.smtp_error!r}"
        ) from exc

    if last_disconnect is not None:
        raise RuntimeError(
            "SMTP server closed the connection during authentication. "
            "For Gmail, ensure 2-Step Verification is enabled and SMTP_PASSWORD is a valid "
            "16-letter Google App Password matching the single Gmail account in SMTP_USER."
        ) from last_disconnect

    logger.info("Email sent successfully to: %s", ", ".join(config.email_to))
