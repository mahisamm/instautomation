"""
Profile audit.

Reads the IG Business profile and returns a list of warnings the creator
should address. These warnings are surfaced in the WhatsApp approval
message so issues get fixed BEFORE more posts go live.

Per-call cost: $0.
"""

from __future__ import annotations

from typing import Optional

import requests

from src.config import settings
from src.logger import logger


def fetch_profile() -> dict:
    if not (settings.ig_user_id and settings.ig_long_lived_token):
        return {}
    r = requests.get(
        f"https://graph.facebook.com/v21.0/{settings.ig_user_id}",
        params={
            "fields": "biography,username,name,website,followers_count,follows_count,media_count,profile_picture_url",
            "access_token": settings.ig_long_lived_token,
        },
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def audit() -> dict:
    """Return {profile: {...}, warnings: [str, ...]}."""
    warnings: list[str] = []
    try:
        p = fetch_profile()
    except Exception as e:
        logger.warning(f"profile fetch failed: {e}")
        return {"profile": {}, "warnings": [f"could not fetch profile ({e})"]}

    bio = (p.get("biography") or "").strip()
    if not bio:
        warnings.append("Bio is empty. Add a 1-line value prop + CTA.")
    elif len(bio) < 30:
        warnings.append("Bio is very short. Aim for 80-150 chars with a CTA.")
    if "dm" not in bio.lower() and "order" not in bio.lower() and "link" not in bio.lower():
        warnings.append("Bio has no clear CTA (DM / order / link). Add one to drive conversions.")
    if not p.get("website"):
        warnings.append("Website link is missing. Add a Linktree / WhatsApp catalog link.")
    if not p.get("profile_picture_url"):
        warnings.append("Profile picture is missing.")
    if (p.get("media_count") or 0) < 9:
        warnings.append("Fewer than 9 posts — grid looks empty. Plan 3 starter posts.")

    return {"profile": p, "warnings": warnings}
