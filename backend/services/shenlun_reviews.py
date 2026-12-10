from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

PAIN_TAGS = ("语言表达", "概括抽象", "规范机制", "信息判定")

_PAIN_TAG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("语言表达", re.compile(r"语言表达类痛点|语言表达类|口语化与非规范词", re.I)),
    ("概括抽象", re.compile(r"概括抽象度|概括抽象|陷入微观细节|具象载体", re.I)),
    ("规范机制", re.compile(r"规范机制|主客观转化|未总结机制|凭空臆测", re.I)),
    ("信息判定", re.compile(r"信息判定|逻辑整合|套话陷阱|不分主次", re.I)),
]


def normalize_pain_tags(raw: list[str] | None, review_md: str = "") -> list[str]:
    """Merge explicit tags with heuristic inference from markdown headings."""
    seen: set[str] = set()
    out: list[str] = []
    for tag in raw or []:
        t = (tag or "").strip()
        if t in PAIN_TAGS and t not in seen:
            seen.add(t)
            out.append(t)
    if not out and review_md.strip():
        for tag, pat in _PAIN_TAG_PATTERNS:
            if pat.search(review_md) and tag not in seen:
                seen.add(tag)
                out.append(tag)
    return out


def extract_pain_snippet(review_md: str, max_len: int = 1200) -> str:
    """Extract pain-point section for daily practice cards."""
    text = (review_md or "").strip()
    if not text:
        return ""
    markers = (
        r"个人提炼痛点分类归纳总览",
        r"痛点分类归纳",
        r"痛点分析与改进建议",
        r"##\s*四、",
    )
    for marker in markers:
        m = re.search(marker, text, re.I)
        if m:
            chunk = text[m.start() :]
            if len(chunk) > max_len:
                return chunk[:max_len].rstrip() + "\n\n…"
            return chunk
    if len(text) > max_len:
        return text[:max_len].rstrip() + "\n\n…"
    return text


def row_to_source_review(row: dict[str, Any], *, question_preview: str = "") -> dict[str, Any]:
    tags_raw = row.get("pain_tags") or "[]"
    try:
        pain_tags = json.loads(tags_raw) if isinstance(tags_raw, str) else list(tags_raw)
    except (json.JSONDecodeError, TypeError):
        pain_tags = []
    review_md = str(row.get("review_md") or "")
    return {
        "id": str(row["id"]),
        "source_id": str(row["source_id"]),
        "node_id": str(row.get("node_id") or ""),
        "review_md": review_md,
        "pain_tags": normalize_pain_tags(pain_tags, review_md),
        "wrong_count": int(row.get("wrong_count") or 0),
        "last_practiced_at": row.get("last_practiced_at") or None,
        "status": str(row.get("status") or "open"),
        "created_at": str(row.get("created_at") or ""),
        "updated_at": str(row.get("updated_at") or ""),
        "question_preview": question_preview,
        "pain_snippet": extract_pain_snippet(review_md),
    }


def _priority_pain_tags(reviews: list[dict[str, Any]]) -> list[str]:
    """Tags ordered by aggregate wrong_count (highest first)."""
    scores: dict[str, int] = {t: 0 for t in PAIN_TAGS}
    for r in reviews:
        wc = int(r.get("wrong_count") or 0)
        tags = r.get("pain_tags") or []
        if isinstance(tags, str):
            try:
                tags = json.loads(tags)
            except json.JSONDecodeError:
                tags = []
        for tag in tags:
            if tag in scores:
                scores[tag] += max(wc, 1)
    return sorted(PAIN_TAGS, key=lambda t: (-scores[t], t))


def _review_score(row: dict[str, Any], priority_tags: list[str]) -> float:
    wc = int(row.get("wrong_count") or 0)
    score = wc * 10.0
    tags = row.get("pain_tags") or []
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except json.JSONDecodeError:
            tags = []
    for i, pt in enumerate(priority_tags):
        if pt in tags:
            score += (len(priority_tags) - i) * 5
    last = row.get("last_practiced_at")
    if not last:
        score += 15
    else:
        try:
            dt = datetime.fromisoformat(str(last).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            days = (datetime.now(timezone.utc) - dt).total_seconds() / 86400
            score += min(days, 30)
        except (ValueError, TypeError):
            score += 10
    updated = row.get("updated_at")
    if updated:
        try:
            dt = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            days = (datetime.now(timezone.utc) - dt).total_seconds() / 86400
            score += min(days, 14) * 0.5
        except (ValueError, TypeError):
            pass
    return score


def pick_daily_reviews(rows: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    """Select up to `limit` reviews for daily practice."""
    if not rows:
        return []
    open_rows = [r for r in rows if str(r.get("status") or "open") == "open"]
    pool = open_rows if open_rows else list(rows)
    priority = _priority_pain_tags(pool)
    ranked = sorted(pool, key=lambda r: (-_review_score(r, priority), str(r.get("updated_at") or "")))
    return ranked[:limit]
