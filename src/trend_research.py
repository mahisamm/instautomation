"""
Trend research for hashtags and content angles.

Strategy: layered cascade with cache.
    1. SQLite cache (TTL from config).
    2. SerpAPI (Google Trends) if SERPAPI_KEY present.
    3. Apify Instagram hashtag actor if APIFY_TOKEN present.
    4. Static fallback dictionary (curated baseline per niche).

Per-call cost: $0 - $0.015. Cached aggressively.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.logger import logger
from src import state


# --- static baseline ------------------------------------------------------
BASELINE = {
    "handmade-fashion": [
        "handmadewithlove", "indianhandmade", "ethnicfashion", "supportsmallbusiness",
        "shopsmall", "handcrafted", "indianwear", "sustainablefashion", "boutique",
        "madeinindia", "ethniccollection", "festivewear", "instafashion", "ootd",
        "indianbride", "explorepage", "fashioninspo", "sareelove",
    ],
    "food": [
        "foodporn", "foodphotography", "foodie", "instafood", "homecooking",
        "indianfood", "streetfood", "foodlover", "delicious", "yummy",
        "foodstagram", "foodblogger", "tasty", "recipe", "homemade",
        "explorepage", "viralfood", "foodgasm",
    ],
    "fitness": [
        "fitness", "workout", "fitnessmotivation", "gym", "fitlife",
        "fitfam", "training", "fitnessjourney", "healthylifestyle", "noexcuses",
        "strongnotskinny", "bodybuilding", "transformation", "fitspo",
        "instafit", "explorepage", "homeworkout", "fitnessgoals",
    ],
}


# --- cache layer ----------------------------------------------------------
def _cached(niche: str) -> Optional[dict]:
    import sqlite3
    from src.state import DB_PATH
    ttl = settings.trend_research.cache_ttl_minutes
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=ttl)).isoformat()
    with sqlite3.connect(DB_PATH) as c:
        row = c.execute(
            "SELECT payload_json FROM trends WHERE niche = ? AND fetched_at > ? "
            "ORDER BY id DESC LIMIT 1",
            (niche, cutoff),
        ).fetchone()
    return json.loads(row[0]) if row else None


def _save_cache(niche: str, payload: dict) -> None:
    import sqlite3
    from src.state import DB_PATH
    with sqlite3.connect(DB_PATH) as c:
        c.execute(
            "INSERT INTO trends(niche, payload_json, fetched_at) VALUES (?, ?, ?)",
            (niche, json.dumps(payload), datetime.now(timezone.utc).isoformat()),
        )
        c.commit()


# --- sources --------------------------------------------------------------
@retry(stop=stop_after_attempt(2), wait=wait_exponential(min=1, max=5))
def _serpapi_trends(niche: str) -> list[str]:
    if not settings.serpapi_key:
        return []
    r = requests.get(
        "https://serpapi.com/search",
        params={
            "engine": "google_trends",
            "q": f"{niche} instagram",
            "api_key": settings.serpapi_key,
        },
        timeout=15,
    )
    r.raise_for_status()
    data = r.json()
    related = data.get("related_topics", {}).get("rising", []) or []
    return [t.get("topic", {}).get("title", "").lower().replace(" ", "") for t in related[:10] if t]


@retry(stop=stop_after_attempt(2), wait=wait_exponential(min=1, max=5))
def _apify_hashtags(niche: str) -> list[str]:
    if not settings.apify_token:
        return []
    run = requests.post(
        "https://api.apify.com/v2/acts/apify~instagram-hashtag-scraper/runs",
        params={"token": settings.apify_token},
        json={"hashtags": [niche.replace("-", "")], "resultsLimit": 30},
        timeout=20,
    )
    run.raise_for_status()
    run_id = run.json()["data"]["id"]

    for _ in range(20):
        time.sleep(3)
        status = requests.get(
            f"https://api.apify.com/v2/actor-runs/{run_id}",
            params={"token": settings.apify_token},
            timeout=10,
        ).json()["data"]["status"]
        if status in ("SUCCEEDED", "FAILED", "ABORTED"):
            break

    if status != "SUCCEEDED":
        return []

    items = requests.get(
        f"https://api.apify.com/v2/actor-runs/{run_id}/dataset/items",
        params={"token": settings.apify_token},
        timeout=10,
    ).json()
    tags: list[str] = []
    for it in items:
        for h in (it.get("hashtags") or []):
            tags.append(h.lstrip("#").lower())
    # Take the top-frequency 25.
    from collections import Counter
    return [t for t, _ in Counter(tags).most_common(25)]


# --- public API -----------------------------------------------------------
def research(niche: Optional[str] = None) -> dict:
    """
    Return: {
        "trending_hashtags": [str, ...],
        "trending_topics":   [str, ...],
        "source":            "cache" | "serpapi" | "apify" | "baseline"
    }
    """
    niche = niche or settings.niche
    if not settings.trend_research.enabled:
        return {"trending_hashtags": BASELINE.get(niche, []), "trending_topics": [], "source": "baseline"}

    cached = _cached(niche)
    if cached:
        cached["source"] = "cache"
        return cached

    tags: list[str] = []
    source = "baseline"

    if "serpapi" in settings.trend_research.sources:
        try:
            tags = _serpapi_trends(niche)
            if tags:
                source = "serpapi"
        except Exception as e:
            logger.warning(f"serpapi failed: {e}")

    if not tags and "apify" in settings.trend_research.sources:
        try:
            tags = _apify_hashtags(niche)
            if tags:
                source = "apify"
        except Exception as e:
            logger.warning(f"apify failed: {e}")

    if not tags:
        tags = BASELINE.get(niche, BASELINE["handmade-fashion"])

    payload = {"trending_hashtags": tags[:25], "trending_topics": [], "source": source}
    _save_cache(niche, payload)
    return payload
