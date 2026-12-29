"""Generate concise Chinese descriptions of repository functionality and purpose."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Iterable

import requests

from .models import TrendingRepo

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_API_BASE = (
    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
)
GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def _extract_json_payload(raw_text: str) -> dict[str, str]:
    """Parse a JSON mapping {full_name: summary} from LLM response text."""
    text = raw_text.strip()
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()

    parsed = json.loads(text)
    if isinstance(parsed, dict):
        # Support either direct {"owner/repo": "summary"} or {"summaries": {...}}
        if "summaries" in parsed and isinstance(parsed["summaries"], dict):
            parsed = parsed["summaries"]
        return {
            str(k).strip(): str(v).strip()
            for k, v in parsed.items()
            if isinstance(v, str) and v.strip()
        }
    if isinstance(parsed, list):
        result: dict[str, str] = {}
        for item in parsed:
            if isinstance(item, dict):
                repo = str(item.get("repo") or item.get("full_name") or "").strip()
                summary = str(item.get("summary") or "").strip()
                if repo and summary:
                    result[repo] = summary
        return result
    raise ValueError("Unexpected JSON structure returned by LLM.")


def _build_gemini_prompt(batch: list[TrendingRepo]) -> str:
    payload = [
        {
            "repo": repo.full_name,
            "language": repo.language or "Unknown",
            "description": repo.description or "(无)",
            "readme_excerpt": repo.readme_excerpt[:600] if repo.readme_excerpt else "",
        }
        for repo in batch
    ]
    return (
        "你是一位资深开源技术编辑。请为以下 GitHub 热门项目分别撰写简短的中文说明。\n"
        "要求：\n"
        "1. 每个项目输出 1~2 句精炼中文（约 40~85 字）：先说明它是什么/核心功能，再说明它的实际作用或适用场景。\n"
        "2. 语言客观、直白、信息密度高，不要写“非常强大”“值得一试”等空话，保留常见技术术语（如 LLM、Agent、RAG、CLI、SDK）。\n"
        "3. 严格返回一个 JSON 对象，key 必须与输入的 repo 字段完全一致，value 为对应的中文说明字符串。\n\n"
        f"项目列表：\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def _call_gemini_batch(
    batch: list[TrendingRepo],
    *,
    api_key: str,
    model: str,
    api_base: str,
    session: requests.Session,
    timeout: int = 45,
    retries: int = 4,
) -> dict[str, str]:
    if not api_key:
        return {}

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }

    body = {
        "model": model,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": "你是严谨的开源技术周报编辑，仅输出合法的 JSON 对象。",
            },
            {
                "role": "user",
                "content": _build_gemini_prompt(batch),
            },
        ],
    }

    for attempt in range(1, retries + 1):
        try:
            resp = session.post(api_base, headers=headers, json=body, timeout=timeout)
            if resp.status_code in {429, 500, 502, 503, 504} and attempt < retries:
                logger.warning(
                    "Gemini API HTTP %d on attempt %d/%d; retrying...",
                    resp.status_code,
                    attempt,
                    retries,
                )
                time.sleep(3 * attempt)
                continue
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError("Gemini response contained no choices.")
            text = str(choices[0].get("message", {}).get("content") or "")
            return _extract_json_payload(text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Gemini batch attempt %d/%d failed: %s", attempt, retries, exc)
            if attempt < retries:
                time.sleep(2 * attempt)

    return {}


def translate_text_to_zh(
    text: str,
    session: requests.Session,
    timeout: int = 10,
) -> str:
    """Fallback free translation using Google Translate public endpoint."""
    cleaned = text.strip()
    if not cleaned:
        return ""
    try:
        resp = session.get(
            GOOGLE_TRANSLATE_URL,
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": "zh-CN",
                "dt": "t",
                "q": cleaned,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data and isinstance(data[0], list):
            translated = "".join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0])
            return translated.strip()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Fallback translation failed: %s", exc)
    return ""


def summarize_repositories(
    repos: Iterable[TrendingRepo],
    *,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-3.5-flash-lite",
    gemini_api_base: str = DEFAULT_GEMINI_API_BASE,
    batch_size: int = 10,
    session: requests.Session | None = None,
) -> None:
    """Populate zh_summary and summary_source on each TrendingRepo in-place."""
    http = session or requests.Session()
    repo_list = list(repos)

    unique_repos: dict[str, TrendingRepo] = {}
    for repo in repo_list:
        if repo.full_name not in unique_repos:
            unique_repos[repo.full_name] = repo

    summaries: dict[str, tuple[str, str]] = {}

    if gemini_api_key:
        unique_items = list(unique_repos.values())
        for idx in range(0, len(unique_items), batch_size):
            if idx > 0:
                time.sleep(1)
            batch = unique_items[idx : idx + batch_size]
            batch_result = _call_gemini_batch(
                batch,
                api_key=gemini_api_key,
                model=gemini_model,
                api_base=gemini_api_base,
                session=http,
            )
            for name, text in batch_result.items():
                summaries[name] = (text, "gemini")
            logger.info(
                "Gemini summarized %d/%d repos in batch %d",
                len(batch_result),
                len(batch),
                idx // batch_size + 1,
            )
    else:
        logger.info("No GEMINI_API_KEY configured; using fallback translation.")

    # Fill any remaining repos via free translation -> native description fallback
    for full_name, repo in unique_repos.items():
        if full_name in summaries:
            continue

        if repo.description:
            translated = translate_text_to_zh(repo.description, session=http)
            if translated:
                summaries[full_name] = (translated, "translate")
                continue
            summaries[full_name] = (repo.description, "fallback")
        else:
            summaries[full_name] = (
                "该仓库未提供官方简介，请点击项目链接查看完整文档与功能说明。",
                "fallback",
            )

    for repo in repo_list:
        summary, source = summaries[repo.full_name]
        repo.zh_summary = summary
        repo.summary_source = source
