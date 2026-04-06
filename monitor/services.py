"""
Service layer: scan logic, scoring, suppression rules.
Kept separate from views so it's easy to test and reuse.
"""
import re
import requests
from datetime import datetime, timezone
from typing import List, Dict, Any

from .models import ContentItem, Flag, Keyword


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def _score(keyword: str, title: str, body: str) -> int:
    """
    Deterministic scoring:
      100  – exact keyword match in title  (whole-word, case-insensitive)
       70  – partial keyword match in title (substring, case-insensitive)
       40  – keyword appears only in body
        0  – no match
    """
    kw = keyword.lower()
    title_lower = title.lower()
    body_lower = body.lower()

    # Exact whole-word match in title
    if re.search(r'\b' + re.escape(kw) + r'\b', title_lower):
        return 100

    # Partial (substring) match in title
    if kw in title_lower:
        return 70

    # Match anywhere in body
    if kw in body_lower:
        return 40

    return 0


# ---------------------------------------------------------------------------
# Content fetching
# ---------------------------------------------------------------------------

MOCK_ARTICLES = [
    {
        "title": "Learn Django Fast",
        "body": "Django is a powerful Python framework for building web applications quickly.",
        "source": "mock",
        "last_updated": "2026-03-20T10:00:00Z",
    },
    {
        "title": "Cooking Tips for Beginners",
        "body": "Best recipes for beginners who want to cook healthy meals.",
        "source": "mock",
        "last_updated": "2026-03-20T10:00:00Z",
    },
    {
        "title": "Python Automation Scripts",
        "body": "Automate repetitive tasks using Python scripts and automation libraries.",
        "source": "mock",
        "last_updated": "2026-03-21T08:00:00Z",
    },
    {
        "title": "Building a Data Pipeline",
        "body": "A data pipeline moves and transforms data between systems efficiently.",
        "source": "mock",
        "last_updated": "2026-03-22T12:00:00Z",
    },
    {
        "title": "Introduction to Machine Learning",
        "body": "Machine learning uses data and automation to build predictive models.",
        "source": "mock",
        "last_updated": "2026-03-23T09:30:00Z",
    },
    {
        "title": "Django REST Framework Tutorial",
        "body": "Build powerful APIs with Django and Django REST Framework.",
        "source": "mock",
        "last_updated": "2026-03-24T14:00:00Z",
    },
]


def fetch_content(source: str = "mock") -> List[Dict[str, Any]]:
    """
    Fetch content items from the given source.
    Supported sources: 'mock', 'newsapi' (requires NEWSAPI_KEY in settings).
    Falls back to mock if the external call fails.
    """
    if source == "newsapi":
        return _fetch_newsapi()
    return MOCK_ARTICLES


def _fetch_newsapi() -> List[Dict[str, Any]]:
    """Fetch top headlines from NewsAPI (free tier)."""
    from django.conf import settings
    api_key = getattr(settings, "NEWSAPI_KEY", None)
    if not api_key:
        raise ValueError("NEWSAPI_KEY not set in settings. Using mock source instead.")

    url = "https://newsapi.org/v2/top-headlines"
    params = {"language": "en", "pageSize": 20, "apiKey": api_key}
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    articles = resp.json().get("articles", [])

    results = []
    for a in articles:
        results.append({
            "title": a.get("title") or "",
            "body": a.get("description") or a.get("content") or "",
            "source": "newsapi",
            "last_updated": a.get("publishedAt") or datetime.now(timezone.utc).isoformat(),
        })
    return results


# ---------------------------------------------------------------------------
# Core scan logic
# ---------------------------------------------------------------------------

def run_scan(source: str = "mock") -> Dict[str, int]:
    """
    Main scan entry point.
    1. Fetch content from source.
    2. Upsert ContentItems (update last_updated if content changed).
    3. For every (keyword, content_item) pair with score > 0:
       - If a Flag already exists and is irrelevant AND content hasn't changed → skip (suppressed).
       - If a Flag already exists and is irrelevant AND content changed → reset to pending with new score.
       - If no Flag exists → create with status=pending.
    Returns summary stats.
    """
    articles = fetch_content(source)
    keywords = list(Keyword.objects.all())

    if not keywords:
        return {"error": "No keywords defined. Add keywords first via POST /keywords/"}

    stats = {"created": 0, "suppressed": 0, "resurfaced": 0, "unchanged": 0}

    for article in articles:
        content_item, _created = _upsert_content_item(article)

        for keyword in keywords:
            score = _score(keyword.name, content_item.title, content_item.body)
            if score == 0:
                continue

            _process_flag(keyword, content_item, score, stats)

    return stats


def _upsert_content_item(article: Dict[str, Any]) -> tuple:
    """
    Insert or update a ContentItem.
    Returns (instance, created_bool).
    """
    from django.utils.dateparse import parse_datetime

    last_updated_raw = article.get("last_updated") or article.get("publishedAt")
    try:
        last_updated = parse_datetime(last_updated_raw) or datetime.now(timezone.utc)
    except Exception:
        last_updated = datetime.now(timezone.utc)

    obj, created = ContentItem.objects.get_or_create(
        title=article["title"],
        source=article["source"],
        defaults={
            "body": article.get("body", ""),
            "last_updated": last_updated,
        },
    )

    if not created and obj.last_updated != last_updated:
        obj.body = article.get("body", "")
        obj.last_updated = last_updated
        obj.save(update_fields=["body", "last_updated"])

    return obj, created


def _process_flag(keyword: Keyword, content_item: ContentItem, score: int, stats: Dict) -> None:
    """
    Apply suppression logic and create/update flags.

    Suppression rule:
      - A flag marked 'irrelevant' stores suppressed_at_content_version = content_item.last_updated
        at the time it was marked irrelevant.
      - On subsequent scans, if content_item.last_updated == suppressed_at_content_version
        the flag stays suppressed (we do nothing).
      - If content_item.last_updated > suppressed_at_content_version the content has changed;
        we reset the flag to 'pending' with the new score so a reviewer sees it again.
    """
    try:
        flag = Flag.objects.get(keyword=keyword, content_item=content_item)
    except Flag.DoesNotExist:
        Flag.objects.create(keyword=keyword, content_item=content_item, score=score)
        stats["created"] += 1
        return

    if flag.status == Flag.STATUS_IRRELEVANT:
        if (
            flag.suppressed_at_content_version is not None
            and content_item.last_updated <= flag.suppressed_at_content_version
        ):
            # Content unchanged – keep suppressed
            stats["suppressed"] += 1
            return
        else:
            # Content changed – resurface
            flag.status = Flag.STATUS_PENDING
            flag.score = score
            flag.suppressed_at_content_version = None
            flag.save(update_fields=["status", "score", "suppressed_at_content_version", "updated_at"])
            stats["resurfaced"] += 1
            return

    # Flag exists but is pending or relevant – just update score if it changed
    if flag.score != score:
        flag.score = score
        flag.save(update_fields=["score", "updated_at"])
    stats["unchanged"] += 1
