"""
Vision analyzer using Anthropic Claude.

Given a local image path, returns a structured dict:
    {
        "subject":   "<one-line>",
        "mood":      "<one or two words>",
        "palette":   ["#hex", ...],
        "objects":   ["...", "..."],
        "niche":     "<niche tag>",
        "occasion":  "<festival/season/etc, or empty>"
    }

Per-call cost: ~$0.005 (Claude Sonnet 4.6, 1 image + ~400 in + ~250 out).
Prompt-cached system prompt cuts cost ~50% on subsequent calls in a 5-min window.
"""

from __future__ import annotations

import base64
import json
import mimetypes
from pathlib import Path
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


SYSTEM = (
    "You are a senior social-media art director. "
    "You receive ONE image and must produce a strict JSON object with keys: "
    "subject, mood, palette (array of 3-5 hex strings), objects (array of strings), "
    "niche, occasion. No prose, no markdown — JSON only."
)


def _image_block(path: Path) -> dict:
    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "image/jpeg"
    b64 = base64.standard_b64encode(path.read_bytes()).decode("ascii")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": mime, "data": b64},
    }


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=20))
def analyze(local_path: str, brief: str = "", draft_id: Optional[int] = None) -> dict:
    """Analyze an image. Pass an optional creator brief for extra grounding."""
    p = Path(local_path)
    if not p.exists():
        raise FileNotFoundError(local_path)

    user_content: list[dict] = [_image_block(p)]
    if brief:
        user_content.append({"type": "text", "text": f"Creator brief:\n{brief}"})
    user_content.append(
        {"type": "text", "text": f"Niche hint: {settings.niche}. Output JSON only."}
    )

    resp = _api().messages.create(
        model=settings.ai.vision_model,
        max_tokens=settings.ai.max_tokens,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user_content}],
    )

    text = "".join(block.text for block in resp.content if getattr(block, "type", "") == "text")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        # Claude occasionally wraps JSON in ``` — strip and retry-parse.
        cleaned = text.strip().strip("`").lstrip("json").strip()
        payload = json.loads(cleaned)

    # Approx cost in cents: input ~0.12 + output ~0.38 = ~0.5c
    state.log_cost("vision_analysis", usd_cents=0.5, draft_id=draft_id)
    logger.info(f"analyzed {p.name} → subject='{payload.get('subject', '?')}'")
    return payload


def smoke() -> str:
    """Confirm the API key works."""
    try:
        _ = _api().messages.create(
            model=settings.ai.vision_model,
            max_tokens=10,
            messages=[{"role": "user", "content": "ping"}],
        )
        return f"Claude reachable, model={settings.ai.vision_model}"
    except Exception as e:
        return f"FAIL: {e}"
