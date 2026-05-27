"""
Caption + hashtag composer using Claude Sonnet 4.6.

Input:  content analysis + trend research + optional creator brief
Output: PostDraft = {caption, hashtags[], alt_text, cta}

Per-call cost: ~$0.012.
"""

from __future__ import annotations

import json
from typing import Optional

import anthropic
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.logger import logger
from src import state

_client: Optional[anthropic.Anthropic] = None


def _api() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    return _client


def _system_prompt() -> str:
    return (
        f"You are a social-media copywriter for the '{settings.niche}' niche. "
        f"Brand voice: {settings.brand_voice}. "
        f"You output strict JSON only — no prose, no markdown. "
        f"Keys: caption (string, <= 2200 chars), hashtags (array of {settings.hashtag_count} lowercase strings, no '#' prefix, "
        f"40% high-volume + 40% mid + 20% niche/branded), alt_text (string, <= 200 chars, accessibility-first), "
        f"cta (string, <= 120 chars). Default CTA if none implied: '{settings.default_cta}'. "
        f"Caption must be skimmable, hook in the first line, use line breaks, max 2-3 emojis. "
        f"Goal: maximize follows + DMs for orders."
    )


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=20))
def generate(
    analysis: dict,
    trends: dict,
    brief: str = "",
    feedback: str = "",
    draft_id: Optional[int] = None,
) -> dict:
    """Compose caption. Pass `feedback` for edit-loop iterations."""
    user_payload = {
        "analysis": analysis,
        "trending": trends,
        "creator_brief": brief or None,
        "feedback_from_creator": feedback or None,
    }
    resp = _api().messages.create(
        model=settings.ai.text_model,
        max_tokens=settings.ai.max_tokens,
        system=[{"type": "text", "text": _system_prompt(), "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}],
    )

    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        cleaned = text.strip("`").lstrip("json").strip()
        out = json.loads(cleaned)

    # Normalize hashtags: lowercase, strip '#', dedupe, cap.
    tags = []
    seen = set()
    for t in out.get("hashtags", []):
        t = str(t).lstrip("#").lower().strip()
        if t and t not in seen:
            seen.add(t)
            tags.append(t)
    out["hashtags"] = tags[: settings.hashtag_count]

    out.setdefault("cta", settings.default_cta)
    out["caption"] = str(out.get("caption", "")).strip()[:2200]
    out["alt_text"] = str(out.get("alt_text", "")).strip()[:200]

    state.log_cost("caption_generation", usd_cents=1.2, draft_id=draft_id)
    logger.info(f"caption ready ({len(out['caption'])} chars, {len(out['hashtags'])} tags)")
    return out
