"""Data models for GitHub Trending digest."""

from dataclasses import dataclass, field


@dataclass
class TrendingRepo:
    """Represents a single repository from a GitHub Trending leaderboard."""

    rank: int
    period: str  # "weekly" or "monthly"
    full_name: str  # "owner/repo"
    url: str
    description: str = ""
    language: str = ""
    language_color: str = "#6b7280"
    total_stars: str = ""
    forks: str = ""
    period_stars: str = ""
    readme_excerpt: str = ""
    zh_summary: str = ""
    summary_source: str = ""  # "gemini", "translate", or "fallback"
    also_in_other_period: bool = field(default=False)
