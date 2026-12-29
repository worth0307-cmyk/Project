"""CLI entry point for the GitHub Trending Weekly & Monthly Top 20 digest."""

from __future__ import annotations

import argparse
from datetime import datetime
import logging
from pathlib import Path
import sys

import requests

from .config import AppConfig
from .email_renderer import BEIJING_TZ, build_email_subject, render_html_email, render_text_email
from .mailer import send_email
from .scraper import enrich_with_readme_excerpts, fetch_trending_repos, mark_dual_listed
from .summarizer import summarize_repositories


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape GitHub Weekly & Monthly Trending Top 20 and send Chinese email digest."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch, summarize, and render the email without sending via SMTP.",
    )
    parser.add_argument(
        "--output-html",
        type=str,
        default="",
        help="Optional path to save the rendered HTML email preview.",
    )
    parser.add_argument(
        "--output-text",
        type=str,
        default="",
        help="Optional path to save the rendered plain-text email preview.",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=None,
        help="Override number of repositories per leaderboard (default: 20).",
    )
    parser.add_argument(
        "--email-to",
        type=str,
        default=None,
        help="Override comma-separated recipient list.",
    )
    return parser.parse_args(argv)


def run_pipeline(args: argparse.Namespace) -> int:
    config = AppConfig.from_env(top_n_override=args.top_n, email_to_override=args.email_to)
    session = requests.Session()

    logging.info("Step 1/4: Fetching GitHub Trending weekly & monthly Top %d...", config.top_n)
    weekly_repos = fetch_trending_repos("weekly", limit=config.top_n, session=session)
    monthly_repos = fetch_trending_repos("monthly", limit=config.top_n, session=session)
    mark_dual_listed(weekly_repos, monthly_repos)

    all_repos = weekly_repos + monthly_repos

    if config.fetch_readme:
        logging.info("Step 2/4: Enriching unique repositories with README excerpts...")
        enrich_with_readme_excerpts(all_repos, github_token=config.github_token, session=session)
    else:
        logging.info("Step 2/4: README enrichment disabled (FETCH_README=false).")

    logging.info("Step 3/4: Generating Chinese functionality & purpose summaries...")
    summarize_repositories(
        all_repos,
        gemini_api_key=config.gemini_api_key,
        gemini_model=config.gemini_model,
        gemini_api_base=config.gemini_api_base,
        session=session,
    )

    now_cst = datetime.now(BEIJING_TZ)
    subject = build_email_subject(now_cst, top_n=config.top_n)
    html_body = render_html_email(
        weekly_repos, monthly_repos, report_date=now_cst, top_n=config.top_n
    )
    text_body = render_text_email(
        weekly_repos, monthly_repos, report_date=now_cst, top_n=config.top_n
    )

    if args.output_html:
        out_path = Path(args.output_html)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_body, encoding="utf-8")
        logging.info("Saved HTML preview to %s", out_path)

    if args.output_text:
        text_path = Path(args.output_text)
        text_path.parent.mkdir(parents=True, exist_ok=True)
        text_path.write_text(text_body, encoding="utf-8")
        logging.info("Saved plain-text preview to %s", text_path)

    if args.dry_run:
        logging.info("Step 4/4: Dry-run enabled; skipping SMTP send.")
        logging.info("Subject: %s", subject)
        logging.info("Target recipients: %s", ", ".join(config.email_to))
        print("\n" + text_body)
        return 0

    logging.info("Step 4/4: Sending email to %s...", ", ".join(config.email_to))
    send_email(
        config=config,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    args = parse_args(argv)
    try:
        return run_pipeline(args)
    except Exception:  # noqa: BLE001
        logging.exception("GitHub Trending digest failed.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
