"""Configuration loading from environment variables."""

from dataclasses import dataclass
import logging
import os

logger = logging.getLogger(__name__)

DEFAULT_RECIPIENTS = "worth0307@gmail.com,renj10200@gmail.com"


def _parse_bool(value: str | None, default: bool = True) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_recipients(raw: str) -> list[str]:
    return [addr.strip() for addr in raw.replace(";", ",").split(",") if addr.strip()]


def _normalize_smtp_user(raw: str, smtp_host: str) -> str:
    """Ensure SMTP_USER is a single clean email address without newlines or multiple entries."""
    cleaned = raw.strip()
    if not cleaned:
        return ""
    candidates = [
        part.strip()
        for part in cleaned.replace(";", ",").replace("\n", ",").split(",")
        if part.strip()
    ]
    if len(candidates) <= 1:
        return candidates[0] if candidates else ""

    selected = candidates[0]
    if "gmail.com" in smtp_host.lower():
        for addr in candidates:
            lower = addr.lower()
            if lower.endswith("@gmail.com") or lower.endswith("@googlemail.com"):
                selected = addr
                break

    logger.warning(
        "SMTP_USER contains %d addresses; using a single sender address for SMTP login. "
        "Please update the SMTP_USER secret to contain only one sender email address.",
        len(candidates),
    )
    return selected


def _normalize_smtp_password(raw: str) -> str:
    """Remove accidental spaces/newlines (e.g., spaced Gmail 16-char App Passwords)."""
    return "".join(raw.split())


@dataclass(frozen=True)
class AppConfig:
    """Application settings loaded from environment variables."""

    top_n: int
    fetch_readme: bool
    github_token: str
    gemini_api_key: str
    gemini_model: str
    gemini_api_base: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    email_from_name: str
    email_to: list[str]

    @classmethod
    def from_env(cls, *, top_n_override: int | None = None, email_to_override: str | None = None) -> "AppConfig":
        raw_top_n = os.getenv("TOP_N", "10").strip() or "10"
        top_n = top_n_override if top_n_override is not None else int(raw_top_n)

        raw_port = os.getenv("SMTP_PORT", "465").strip() or "465"
        smtp_host = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()
        raw_recipients = (
            email_to_override
            if email_to_override and email_to_override.strip()
            else (os.getenv("EMAIL_TO") or DEFAULT_RECIPIENTS)
        )

        api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("LLM_API_KEY") or "").strip()

        return cls(
            top_n=max(1, min(top_n, 25)),
            fetch_readme=_parse_bool(os.getenv("FETCH_README"), default=True),
            github_token=os.getenv("GITHUB_TOKEN", "").strip(),
            gemini_api_key=api_key,
            gemini_model=(os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip(),
            gemini_api_base=(
                os.getenv("GEMINI_API_BASE")
                or "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            ).strip(),
            smtp_host=smtp_host,
            smtp_port=int(raw_port),
            smtp_user=_normalize_smtp_user(os.getenv("SMTP_USER", ""), smtp_host),
            smtp_password=_normalize_smtp_password(os.getenv("SMTP_PASSWORD", "")),
            email_from_name=(os.getenv("EMAIL_FROM_NAME") or "GitHub Trending 周报").strip(),
            email_to=_parse_recipients(raw_recipients),
        )
