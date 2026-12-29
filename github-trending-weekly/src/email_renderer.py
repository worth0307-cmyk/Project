"""Render HTML and plain-text email digests for GitHub Trending Weekly & Monthly Top 20."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
import re

from .models import TrendingRepo

BEIJING_TZ = timezone(timedelta(hours=8))
_NUMBER_RE = re.compile(r"([\d,]+)")


def _format_period_stars_zh(period_stars: str, period: str) -> str:
    """Convert e.g. '6,797 stars this week' into '本周 +6,797 ★'."""
    if not period_stars:
        return ""
    match = _NUMBER_RE.search(period_stars)
    label = "本周" if period == "weekly" else "本月"
    if match:
        return f"{label} +{match.group(1)} ★"
    return period_stars


def _rank_badge_colors(rank: int) -> tuple[str, str]:
    """Return (background, text_color) for rank badge."""
    if rank == 1:
        return ("#fef3c7", "#b45309")
    if rank == 2:
        return ("#f1f5f9", "#475569")
    if rank == 3:
        return ("#ffedd5", "#c2410c")
    return ("#eff6ff", "#1d4ed8")


def _render_repo_card_html(repo: TrendingRepo) -> str:
    bg, fg = _rank_badge_colors(repo.rank)
    safe_name = escape(repo.full_name)
    safe_url = escape(repo.url, quote=True)
    safe_summary = escape(repo.zh_summary or repo.description or "暂无简介")
    safe_lang = escape(repo.language)
    safe_color = escape(repo.language_color or "#6b7280", quote=True)
    safe_stars = escape(repo.total_stars)
    safe_period_stars = escape(_format_period_stars_zh(repo.period_stars, repo.period))

    dual_badge = ""
    if repo.also_in_other_period:
        dual_badge = (
            ' <span style="display:inline-block;margin-left:6px;padding:1px 7px;'
            "font-size:11px;font-weight:600;color:#7c3aed;background-color:#f3e8ff;"
            'border-radius:10px;vertical-align:middle;">周/月双榜</span>'
        )

    meta_parts: list[str] = []
    if safe_lang:
        meta_parts.append(
            f'<span style="display:inline-block;margin-right:14px;">'
            f'<span style="display:inline-block;width:9px;height:9px;border-radius:50%;'
            f'background-color:{safe_color};margin-right:5px;vertical-align:middle;"></span>'
            f"{safe_lang}</span>"
        )
    if safe_stars:
        meta_parts.append(
            f'<span style="display:inline-block;margin-right:14px;">总 Star: {safe_stars}</span>'
        )
    if safe_period_stars:
        meta_parts.append(
            f'<span style="display:inline-block;color:#059669;font-weight:600;">'
            f"{safe_period_stars}</span>"
        )
    meta_html = "".join(meta_parts)

    return f"""
    <tr>
      <td style="padding:0 0 12px 0;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
               style="background-color:#ffffff;border:1px solid #e5e7eb;border-radius:10px;">
          <tr>
            <td style="padding:16px 18px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td style="vertical-align:top;">
                    <span style="display:inline-block;min-width:26px;padding:2px 7px;margin-right:8px;
                                 font-size:12px;font-weight:700;text-align:center;
                                 color:{fg};background-color:{bg};border-radius:6px;vertical-align:middle;">
                      #{repo.rank}
                    </span>
                    <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
                       style="font-size:16px;font-weight:700;color:#0f172a;text-decoration:none;vertical-align:middle;">
                      {safe_name}
                    </a>{dual_badge}
                  </td>
                </tr>
                <tr>
                  <td style="padding-top:8px;font-size:12px;color:#64748b;line-height:1.5;">
                    {meta_html}
                  </td>
                </tr>
                <tr>
                  <td style="padding-top:10px;font-size:14px;color:#1e293b;line-height:1.65;">
                    {safe_summary}
                  </td>
                </tr>
                <tr>
                  <td style="padding-top:8px;font-size:12px;line-height:1.4;word-break:break-all;">
                    <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
                       style="color:#2563eb;text-decoration:underline;">{safe_url}</a>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>
    """


def _render_section_html(title: str, subtitle: str, accent_color: str, repos: list[TrendingRepo]) -> str:
    cards = "".join(_render_repo_card_html(repo) for repo in repos)
    return f"""
    <tr>
      <td style="padding:22px 0 10px 0;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
          <tr>
            <td style="border-left:4px solid {accent_color};padding-left:12px;">
              <div style="font-size:18px;font-weight:700;color:#0f172a;line-height:1.3;">
                {escape(title)}
              </div>
              <div style="font-size:12px;color:#64748b;padding-top:3px;">
                {escape(subtitle)}
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
    {cards}
    """


def build_email_subject(report_date: datetime | None = None, top_n: int = 20) -> str:
    """Create the email subject with Beijing date."""
    now_cst = (report_date or datetime.now(BEIJING_TZ)).astimezone(BEIJING_TZ)
    return f"GitHub 热门项目排行榜（每周 & 每月 Top {top_n}）| {now_cst.strftime('%Y-%m-%d')}"


def render_html_email(
    weekly: list[TrendingRepo],
    monthly: list[TrendingRepo],
    report_date: datetime | None = None,
    top_n: int = 20,
) -> str:
    """Render an Outlook & Gmail compatible HTML email digest."""
    now_cst = (report_date or datetime.now(BEIJING_TZ)).astimezone(BEIJING_TZ)
    date_label = now_cst.strftime("%Y年%m月%d日 %H:%M (北京时间)")

    weekly_section = _render_section_html(
        title=f"每周热门 Top {len(weekly)}（Weekly Trending）",
        subtitle="过去 7 天 GitHub 全语言增速最快的开源项目",
        accent_color="#2563eb",
        repos=weekly,
    )
    monthly_section = _render_section_html(
        title=f"每月热门 Top {len(monthly)}（Monthly Trending）",
        subtitle="过去 30 天 GitHub 全语言关注度最高的开源项目",
        accent_color="#059669",
        repos=monthly,
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>GitHub 热门项目排行榜</title>
</head>
<body style="margin:0;padding:0;background-color:#f3f4f6;
             font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
         style="background-color:#f3f4f6;padding:24px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" width="680" cellpadding="0" cellspacing="0" border="0"
               style="max-width:680px;width:100%;">
          <!-- Header -->
          <tr>
            <td style="background-color:#0f172a;border-radius:12px;padding:24px 26px;color:#ffffff;">
              <div style="font-size:12px;letter-spacing:1px;text-transform:uppercase;color:#93c5fd;font-weight:600;">
                GITHUB TRENDING DIGEST
              </div>
              <div style="font-size:22px;font-weight:700;padding-top:6px;line-height:1.35;">
                GitHub 每周 &amp; 每月热门项目 Top {top_n}
              </div>
              <div style="font-size:13px;color:#cbd5e1;padding-top:8px;">
                推送时间：{escape(date_label)} &nbsp;|&nbsp; 本周 {len(weekly)} 项 · 本月 {len(monthly)} 项
              </div>
            </td>
          </tr>

          <!-- Weekly Trending -->
          {weekly_section}

          <!-- Monthly Trending -->
          {monthly_section}

          <!-- Footer -->
          <tr>
            <td style="padding:18px 8px 8px 8px;text-align:center;font-size:12px;color:#94a3b8;line-height:1.6;">
              数据来源：
              <a href="https://github.com/trending?since=weekly" style="color:#64748b;">GitHub Weekly Trending</a>
              &nbsp;·&nbsp;
              <a href="https://github.com/trending?since=monthly" style="color:#64748b;">GitHub Monthly Trending</a>
              <br />
              本邮件由 GitHub Actions 自动定时生成并推送（每天北京时间 09:20）。
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def render_text_email(
    weekly: list[TrendingRepo],
    monthly: list[TrendingRepo],
    report_date: datetime | None = None,
    top_n: int = 20,
) -> str:
    """Render a clean plain-text email fallback."""
    now_cst = (report_date or datetime.now(BEIJING_TZ)).astimezone(BEIJING_TZ)
    lines = [
        f"GitHub 每周 & 每月热门项目 Top {top_n}（{now_cst.strftime('%Y-%m-%d %H:%M 北京时间')}）",
        "=" * 64,
        "",
    ]

    for heading, repos in [
        (f"【每周热门 Top {len(weekly)}】", weekly),
        (f"【每月热门 Top {len(monthly)}】", monthly),
    ]:
        lines.append(heading)
        lines.append("-" * 64)
        for repo in repos:
            meta = []
            if repo.language:
                meta.append(repo.language)
            if repo.total_stars:
                meta.append(f"总 Star: {repo.total_stars}")
            period_label = _format_period_stars_zh(repo.period_stars, repo.period)
            if period_label:
                meta.append(period_label)
            if repo.also_in_other_period:
                meta.append("周/月双榜")

            meta_str = f" ({' | '.join(meta)})" if meta else ""
            lines.append(f"{repo.rank}. {repo.full_name}{meta_str}")
            lines.append(f"   说明：{repo.zh_summary or repo.description or '暂无简介'}")
            lines.append(f"   链接：{repo.url}")
            lines.append("")

    return "\n".join(lines).strip() + "\n"
