"""Unit tests for the GitHub Trending weekly & monthly digest pipeline."""

from __future__ import annotations

from datetime import datetime
import json
import os
import unittest
from unittest.mock import MagicMock, patch

from src.config import AppConfig, DEFAULT_RECIPIENTS
from src.email_renderer import (
    BEIJING_TZ,
    build_email_subject,
    render_html_email,
    render_text_email,
)
from src.mailer import build_email_message
from src.models import TrendingRepo
from src.scraper import clean_readme_excerpt, mark_dual_listed, parse_trending_html
from src.summarizer import _extract_json_payload, summarize_repositories


SAMPLE_HTML = """
<html><body>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/acme/awesome-agent">
      <span class="text-normal">acme /</span> awesome-agent
    </a>
  </h2>
  <p class="col-9 color-fg-muted my-1">
    A fast open-source agent framework for workflow automation.
  </p>
  <div class="f6 color-fg-muted mt-2">
    <span>
      <span class="repo-language-color" style="background-color: #3572A5"></span>
      <span itemprop="programmingLanguage">Python</span>
    </span>
    <a href="/acme/awesome-agent/stargazers">12,345</a>
    <a href="/acme/awesome-agent/forks">1,234</a>
    <span class="d-inline-block float-sm-right">2,500 stars this week</span>
  </div>
</article>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/foo/bar-cli">foo / bar-cli</a>
  </h2>
  <div class="f6 color-fg-muted mt-2">
    <a href="/foo/bar-cli/stargazers">980</a>
    <span class="d-inline-block float-sm-right">410 stars this week</span>
  </div>
</article>
</body></html>
"""


class TestScraper(unittest.TestCase):
    def test_parse_trending_html(self) -> None:
        repos = parse_trending_html(SAMPLE_HTML, period="weekly", limit=10)
        self.assertEqual(len(repos), 2)

        first = repos[0]
        self.assertEqual(first.rank, 1)
        self.assertEqual(first.full_name, "acme/awesome-agent")
        self.assertEqual(first.url, "https://github.com/acme/awesome-agent")
        self.assertEqual(first.language, "Python")
        self.assertEqual(first.language_color, "#3572A5")
        self.assertEqual(first.total_stars, "12,345")
        self.assertEqual(first.forks, "1,234")
        self.assertEqual(first.period_stars, "2,500 stars this week")
        self.assertIn("agent framework", first.description)

        second = repos[1]
        self.assertEqual(second.rank, 2)
        self.assertEqual(second.full_name, "foo/bar-cli")
        self.assertEqual(second.description, "")
        self.assertEqual(second.language, "")

    def test_clean_readme_excerpt(self) -> None:
        raw = """
        <!-- hidden comment -->
        [![CI](https://img.shields.io/badge/ci-ok-green)](https://example.com)
        # Awesome Project
        ![Banner](banner.png)
        This tool [automates deployments](https://example.com) with zero config.
        ```bash
        echo "ignored code"
        ```
        """
        cleaned = clean_readme_excerpt(raw, max_chars=200)
        self.assertIn("Awesome Project", cleaned)
        self.assertIn("automates deployments", cleaned)
        self.assertNotIn("hidden comment", cleaned)
        self.assertNotIn("ignored code", cleaned)

    def test_mark_dual_listed(self) -> None:
        w = [
            TrendingRepo(rank=1, period="weekly", full_name="a/one", url="https://github.com/a/one"),
            TrendingRepo(rank=2, period="weekly", full_name="b/two", url="https://github.com/b/two"),
        ]
        m = [
            TrendingRepo(rank=1, period="monthly", full_name="b/two", url="https://github.com/b/two"),
            TrendingRepo(rank=2, period="monthly", full_name="c/three", url="https://github.com/c/three"),
        ]
        mark_dual_listed(w, m)
        self.assertFalse(w[0].also_in_other_period)
        self.assertTrue(w[1].also_in_other_period)
        self.assertTrue(m[0].also_in_other_period)
        self.assertFalse(m[1].also_in_other_period)


class TestSummarizer(unittest.TestCase):
    def test_extract_json_payload_handles_fences(self) -> None:
        raw = '```json\n{"acme/awesome-agent": "开源工作流自动化框架。"}\n```'
        parsed = _extract_json_payload(raw)
        self.assertEqual(parsed["acme/awesome-agent"], "开源工作流自动化框架。")

    def test_summarize_deduplicates_and_falls_back(self) -> None:
        repo_w = TrendingRepo(
            rank=1,
            period="weekly",
            full_name="acme/awesome-agent",
            url="https://github.com/acme/awesome-agent",
            description="Open-source agent framework",
        )
        repo_m = TrendingRepo(
            rank=1,
            period="monthly",
            full_name="acme/awesome-agent",
            url="https://github.com/acme/awesome-agent",
            description="Open-source agent framework",
        )
        repo_fallback = TrendingRepo(
            rank=2,
            period="monthly",
            full_name="foo/bar-cli",
            url="https://github.com/foo/bar-cli",
            description="Fast CLI utility",
        )

        mock_session = MagicMock()
        gemini_resp = MagicMock()
        gemini_resp.status_code = 200
        gemini_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"acme/awesome-agent": "一款开源 AI Agent 框架，用于自动化构建复杂工作流。"},
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        mock_session.post.return_value = gemini_resp

        translate_resp = MagicMock()
        translate_resp.status_code = 200
        translate_resp.json.return_value = [[["快速命令行工具", "Fast CLI utility", None, None, 1]]]
        mock_session.get.return_value = translate_resp

        summarize_repositories(
            [repo_w, repo_m, repo_fallback],
            gemini_api_key="test-key",
            session=mock_session,
        )

        # Gemini should be called once for the 2 unique repos
        self.assertEqual(mock_session.post.call_count, 1)
        self.assertEqual(repo_w.zh_summary, repo_m.zh_summary)
        self.assertEqual(repo_w.summary_source, "gemini")
        # Repo omitted by Gemini falls back to translation
        self.assertEqual(repo_fallback.zh_summary, "快速命令行工具")
        self.assertEqual(repo_fallback.summary_source, "translate")


class TestEmailRenderingAndConfig(unittest.TestCase):
    def test_config_default_recipients(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            cfg = AppConfig.from_env()
        self.assertEqual(cfg.top_n, 20)
        self.assertEqual(cfg.email_to, ["worth0307@gmail.com", "Jie.Ren@adidas.com"])
        self.assertEqual(DEFAULT_RECIPIENTS, "worth0307@gmail.com,Jie.Ren@adidas.com")

    def test_config_sanitizes_smtp_credentials(self) -> None:
        env = {
            "SMTP_USER": "other@example.com, worth0307@gmail.com\n",
            "SMTP_PASSWORD": "abcd efgh ijkl mnop\n",
        }
        with patch.dict(os.environ, env, clear=True):
            cfg = AppConfig.from_env()
        self.assertEqual(cfg.smtp_user, "worth0307@gmail.com")
        self.assertEqual(cfg.smtp_password, "abcdefghijklmnop")

    def test_render_html_and_text_and_mime(self) -> None:
        fixed_dt = datetime(2026, 12, 28, 9, 20, tzinfo=BEIJING_TZ)
        weekly = [
            TrendingRepo(
                rank=1,
                period="weekly",
                full_name="acme/awesome-agent",
                url="https://github.com/acme/awesome-agent",
                language="Python",
                total_stars="12,345",
                period_stars="2,500 stars this week",
                zh_summary="开源 AI Agent 框架，可用于编排自动化工作流。",
                also_in_other_period=True,
            )
        ]
        monthly = [
            TrendingRepo(
                rank=1,
                period="monthly",
                full_name="acme/awesome-agent",
                url="https://github.com/acme/awesome-agent",
                language="Python",
                total_stars="12,345",
                period_stars="9,800 stars this month",
                zh_summary="开源 AI Agent 框架，可用于编排自动化工作流。",
                also_in_other_period=True,
            )
        ]

        subject = build_email_subject(fixed_dt)
        self.assertIn("2026-12-28", subject)
        self.assertIn("Top 20", subject)

        html = render_html_email(weekly, monthly, report_date=fixed_dt)
        self.assertIn("Top 20", html)
        self.assertIn("acme/awesome-agent", html)
        self.assertIn("https://github.com/acme/awesome-agent", html)
        self.assertIn("本周 +2,500 ★", html)
        self.assertIn("本月 +9,800 ★", html)
        self.assertIn("周/月双榜", html)

        text = render_text_email(weekly, monthly, report_date=fixed_dt)
        self.assertIn("Top 20", text)
        self.assertIn("1. acme/awesome-agent", text)
        self.assertIn("链接：https://github.com/acme/awesome-agent", text)

        cfg = AppConfig(
            top_n=20,
            fetch_readme=True,
            github_token="",
            gemini_api_key="",
            gemini_model="gemini-3.5-flash-lite",
            gemini_api_base="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            smtp_host="smtp.gmail.com",
            smtp_port=465,
            smtp_user="worth0307@gmail.com",
            smtp_password="secret",
            email_from_name="GitHub Trending 周报",
            email_to=["worth0307@gmail.com", "Jie.Ren@adidas.com"],
        )
        msg = build_email_message(config=cfg, subject=subject, text_body=text, html_body=html)
        self.assertEqual(msg["To"], "worth0307@gmail.com, Jie.Ren@adidas.com")
        self.assertTrue(msg.is_multipart())


if __name__ == "__main__":
    unittest.main()
