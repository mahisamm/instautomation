"""
Post-publish metrics snapshots.

For each published post we record reach/impressions/likes/saves/profile_visits
at T+1h, T+24h, T+7d so the orchestrator can later answer:
    "Which captions / times drove the most follower growth or DMs?"
"""

from __future__ import annotations

import requests

from src.config import settings
from src.logger import logger
from src import state


def snapshot(media_id: str, post_id: int) -> None:
    """Pull current insights for `media_id` and store a row in `metrics`."""
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{media_id}/insights",
            params={
                "metric": "impressions,reach,likes,saved",
                "access_token": settings.ig_long_lived_token,
            },
            timeout=15,
        )
        r.raise_for_status()
        data = r.json().get("data", [])
        flat = {item["name"]: item["values"][0].get("value", 0) for item in data}

        # profile_visits is an account-level metric on the day of the post.
        try:
            r2 = requests.get(
                f"https://graph.facebook.com/v21.0/{settings.ig_user_id}/insights",
                params={
                    "metric": "profile_views",
                    "period": "day",
                    "access_token": settings.ig_long_lived_token,
                },
                timeout=10,
            )
            r2.raise_for_status()
            views = r2.json()["data"][0]["values"][-1].get("value", 0)
            flat["profile_visits"] = views
        except Exception:
            pass

        state.save_metrics(post_id, flat)
        logger.info(f"metrics snapshot for media={media_id}: {flat}")
    except Exception as e:
        logger.warning(f"metrics snapshot failed for {media_id}: {e}")
