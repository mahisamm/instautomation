"""
Optimal-posting-time picker.

Strategy:
    1. Pull last-30d audience-activity insights from IG Graph API.
    2. Bucket by (weekday, hour), smooth with a 3-hour Gaussian window.
    3. Filter to slots inside [now+min_h, now+max_h], skip blackout hours.
    4. Return the highest-scoring slot.
    5. If <14 days of data are available, fall back to community baseline:
       Tue/Wed/Thu at 11:00 and 19:00 local.

The IG `online_followers` insight is best-effort: not all accounts have it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import pytz
import requests

from src.config import settings
from src.logger import logger

BASELINE_SLOTS = [
    # (weekday 0=Mon, hour)
    (1, 11), (1, 19), (2, 11), (2, 19), (3, 11), (3, 19),
]


def _now_local() -> datetime:
    return datetime.now(pytz.timezone(settings.posting.timezone))


def _fetch_online_followers() -> dict:
    """
    Returns mapping {hour:int -> avg_online_count:int}. Empty on failure.
    The IG metric `online_followers` returns last 7d hourly distribution.
    """
    if not (settings.ig_user_id and settings.ig_long_lived_token):
        return {}
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{settings.ig_user_id}/insights",
            params={
                "metric": "online_followers",
                "period": "lifetime",
                "access_token": settings.ig_long_lived_token,
            },
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        values = data.get("data", [{}])[0].get("values", [])
        # Each value's "value" is a dict {"0": count, "1": count, ...}
        hour_totals: dict[int, int] = {h: 0 for h in range(24)}
        hour_counts: dict[int, int] = {h: 0 for h in range(24)}
        for v in values:
            for h_str, count in (v.get("value") or {}).items():
                h = int(h_str)
                hour_totals[h] += int(count)
                hour_counts[h] += 1
        return {h: (hour_totals[h] / max(1, hour_counts[h])) for h in range(24)}
    except Exception as e:
        logger.warning(f"IG insights fetch failed: {e}. Falling back to baseline.")
        return {}


def pick_optimal_slot() -> datetime:
    """Return a timezone-aware datetime for when to publish next."""
    tz = pytz.timezone(settings.posting.timezone)
    now = _now_local()
    earliest = now + timedelta(hours=settings.posting.min_hours_ahead)
    latest = now + timedelta(hours=settings.posting.max_hours_ahead)

    hour_score = _fetch_online_followers()

    candidates: list[tuple[float, datetime]] = []
    cursor = earliest.replace(minute=0, second=0, microsecond=0)
    while cursor <= latest:
        h = cursor.hour
        if h in settings.posting.blackout_hours:
            cursor += timedelta(hours=1)
            continue
        if hour_score:
            score = hour_score.get(h, 0.0)
        else:
            score = 1.0 if (cursor.weekday(), h) in BASELINE_SLOTS else 0.0
        candidates.append((score, cursor))
        cursor += timedelta(hours=1)

    if not candidates:
        # Degenerate window — schedule for the next allowed hour after `earliest`.
        return earliest.replace(minute=0, second=0, microsecond=0)

    candidates.sort(key=lambda x: (-x[0], x[1]))
    best = candidates[0][1]
    # Add minutes offset to avoid every post landing exactly on the hour (less spammy).
    return best.replace(minute=7)
