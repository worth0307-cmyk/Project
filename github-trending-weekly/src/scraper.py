"""Scraper for GitHub Trending (Weekly & Monthly) and optional README enrichment."""

from __future__ import annotations

import logging
import re
import time
from typing import Iterable

from bs4 import BeautifulSoup
import requests

from .models import TrendingRepo

logger = logging.getLogger(__name__)

TRENDING_URL = "https://github.com/trending"
GITHUB_API_BASE = "https://api.github.com"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_COLOR_RE = re.compile(r"background-color\s*:\s*(#[0-9a-fA-F]{3,8})")
_WHITESPACE_RE = re.compile(r"\s+")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_MD_BADGE_LINE_RE = re.compile(r"^\s*(\[!\[.*?\]\(.*?\)\]\(.*?\)\s*)+$", re.MULTILINE)


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    return _WHITESPACE_RE.sub(" ", value).strip()


def clean_readme_excerpt(raw_markdown: str, max_chars: int = 1000) -> str:
    """Strip badges, HTML tags, and excessive whitespace from README markdown."""
    text = _HTML_COMMENT_RE.sub(" ", raw_markdown)
    text = _MD_BADGE_LINE_RE.sub(" ", text)
    text = _MD_IMAGE_RE.sub(" ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _HTML_TAG_RE.sub(" ", text)
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    lines = [line.strip(" #*>-|`") for line in text.splitlines()]
    non_empty = [line for line in lines if len(line) >= 3]
    joined = _WHITESPACE_RE.sub(" ", " ".join(non_empty)).strip()
    if len(joined) > max_chars:
        return joined[:max_chars].rsplit(" ", 1)[0] + "..."
    return joined


def parse_trending_html(html: str, period: str, limit: int = 20) -> list[TrendingRepo]:
    """Parse GitHub Trending HTML into a list of TrendingRepo objects."""
    soup = BeautifulSoup(html, "html.parser")
    articles = soup.select("article.Box-row")
    repos: list[TrendingRepo] = []

    for article in articles:
        if len(repos) >= limit:
            break

        heading_link = article.select_one("h2 a[href]")
        if not heading_link:
            continue

        href = (heading_link.get("href") or "").strip()
        full_name = href.strip("/")
        if "/" not in full_name:
            continue
        url = f"https://github.com/{full_name}"

        desc_el = article.select_one("p")
        description = _clean_text(desc_el.get_text()) if desc_el else ""

        lang_el = article.select_one('span[itemprop="programmingLanguage"]')
        language = _clean_text(lang_el.get_text()) if lang_el else ""

        language_color = "#6b7280"
        color_el = article.select_one("span.repo-language-color")
        if color_el and color_el.get("style"):
            match = _COLOR_RE.search(str(color_el.get("style")))
            if match:
                language_color = match.group(1)

        stars_el = article.select_one('a[href$="/stargazers"]')
        total_stars = _clean_text(stars_el.get_text()) if stars_el else ""

        forks_el = article.select_one('a[href$="/forks"]')
        forks = _clean_text(forks_el.get_text()) if forks_el else ""

        period_stars = ""
        period_el = article.select_one("span.float-sm-right")
        if period_el:
            period_stars = _clean_text(period_el.get_text())

        repos.append(
            TrendingRepo(
                rank=len(repos) + 1,
                period=period,
                full_name=full_name,
                url=url,
                description=description,
                language=language,
                language_color=language_color,
                total_stars=total_stars,
                forks=forks,
                period_stars=period_stars,
            )
        )

    return repos


def fetch_trending_repos(
    period: str,
    limit: int = 20,
    session: requests.Session | None = None,
    timeout: int = 20,
    retries: int = 3,
) -> list[TrendingRepo]:
    """Fetch and parse GitHub Trending repositories for a period ('weekly' or 'monthly')."""
    if period not in {"daily", "weekly", "monthly"}:
        raise ValueError(f"Unsupported trending period: {period}")

    http = session or requests.Session()
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            resp = http.get(
                TRENDING_URL,
                params={"since": period},
                headers=DEFAULT_HEADERS,
                timeout=timeout,
            )
            resp.raise_for_status()
            repos = parse_trending_html(resp.text, period=period, limit=limit)
            if not repos:
                raise RuntimeError(f"Parsed 0 repositories from GitHub Trending ({period}).")
            logger.info("Fetched %d trending repos for period=%s", len(repos), period)
            return repos
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            logger.warning(
                "Attempt %d/%d failed for trending(%s): %s", attempt, retries, period, exc
            )
            if attempt < retries:
                time.sleep(2 * attempt)

    raise RuntimeError(f"Failed to fetch GitHub Trending ({period}): {last_error}") from last_error


def enrich_with_readme_excerpts(
    repos: Iterable[TrendingRepo],
    github_token: str = "",
    session: requests.Session | None = None,
    timeout: int = 8,
) -> None:
    """Fetch concise README excerpts for unique repositories via GitHub REST API.

    Failures on individual repos are logged and skipped gracefully so summarization
    can still proceed using repository names and native descriptions.
    """
    http = session or requests.Session()
    headers = {
        "Accept": "application/vnd.github.raw+json",
        "User-Agent": "github-trending-weekly-digest",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    cache: dict[str, str] = {}
    repo_list = list(repos)

    for repo in repo_list:
        if repo.full_name in cache:
            repo.readme_excerpt = cache[repo.full_name]
            continue

        excerpt = ""
        try:
            resp = http.get(
                f"{GITHUB_API_BASE}/repos/{repo.full_name}/readme",
                headers=headers,
                timeout=timeout,
            )
            if resp.status_code == 200 and resp.text:
                excerpt = clean_readme_excerpt(resp.text, max_chars=900)
            elif resp.status_code == 403:
                logger.warning(
                    "GitHub API rate limit reached while fetching README for %s; skipping remaining READMEs.",
                    repo.full_name,
                )
                break
        except Exception as exc:  # noqa: BLE001
            logger.debug("README fetch skipped for %s: %s", repo.full_name, exc)

        cache[repo.full_name] = excerpt
        repo.readme_excerpt = excerpt


def mark_dual_listed(weekly: list[TrendingRepo], monthly: list[TrendingRepo]) -> None:
    """Mark repositories that appear in both Weekly and Monthly leaderboards."""
    weekly_names = {repo.full_name for repo in weekly}
    monthly_names = {repo.full_name for repo in monthly}
    overlap = weekly_names & monthly_names
    for repo in weekly:
        if repo.full_name in overlap:
            repo.also_in_other_period = True
    for repo in monthly:
        if repo.full_name in overlap:
            repo.also_in_other_period = True
