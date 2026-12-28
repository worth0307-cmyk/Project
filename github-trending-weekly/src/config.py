"""Configuration loading from environment variables."""

from dataclasses import dataclass
import os


DEFAULT_RECIPIENTS = "renj10200@gmail.com,Jie.Ren@adidas.com"


def _parse_bool(value: str | None, default: bool = True) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_recipients(raw: str) -> list[str]:
    return [addr.strip() for addr in raw.replace(";", ",").split(",") if addr.strip()]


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
            smtp_host=(os.getenv("SMTP_HOST") or "smtp.gmail.com").strip(),
            smtp_port=int(raw_port),
            smtp_user=os.getenv("SMTP_USER", "").strip(),
            smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
            email_from_name=(os.getenv("EMAIL_FROM_NAME") or "GitHub Trending 周报").strip(),
            email_to=_parse_recipients(raw_recipients),
        )
