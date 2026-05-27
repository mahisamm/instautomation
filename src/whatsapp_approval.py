"""
WhatsApp approval flow via Twilio.

Outbound: sends a preview of the draft post — caption excerpt, hashtags,
scheduled time, profile warnings — and tells the creator to reply:
    1   APPROVE
    2 <text>   EDIT with feedback
    3   REJECT

Inbound: parsed by `handle_inbound` (called from Flask webhook in
orchestrator.py).

Per-call cost: ~$0.005 outbound + $0.005 inbound = ~$0.01 / approval.
"""

from __future__ import annotations

import json
from typing import Optional

from twilio.rest import Client

from src.config import settings
from src.logger import logger
from src import state


_client: Optional[Client] = None


def _twilio() -> Client:
    global _client
    if _client is None:
        _client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
    return _client


def _format_preview(draft: dict, profile_warnings: list[str]) -> str:
    caption_excerpt = draft["caption"][:280] + ("…" if len(draft["caption"]) > 280 else "")
    tags = " ".join(f"#{t}" for t in json.loads(draft["hashtags_json"])[:8])
    warn = ("\n\n⚠️ Profile fixes:\n• " + "\n• ".join(profile_warnings)) if profile_warnings else ""
    return (
        f"🎯 New post draft #{draft['id']}\n"
        f"📅 Scheduled: {draft['scheduled_at']}\n\n"
        f"📝 Caption:\n{caption_excerpt}\n\n"
        f"🏷 Tags: {tags}\n"
        f"🪧 ALT: {draft.get('alt_text', '')}\n"
        f"➡️ CTA: {draft.get('cta', '')}"
        f"{warn}\n\n"
        f"Reply:\n1 — APPROVE & schedule\n2 <feedback> — EDIT\n3 — REJECT"
    )


def send_preview(draft: dict, profile_warnings: list[str]) -> str:
    """Send the approval message. Returns Twilio message SID."""
    if settings.no_whatsapp:
        logger.warning("--no-whatsapp set; auto-approving draft")
        state.update_draft_status(draft["id"], "APPROVED")
        return "skipped"

    body = _format_preview(draft, profile_warnings)
    msg = _twilio().messages.create(
        from_=settings.twilio_whatsapp_from,
        to=settings.creator_whatsapp_to,
        body=body,
    )
    state.update_draft_status(draft["id"], "PENDING_APPROVAL")
    state.log_cost("whatsapp_outbound", usd_cents=0.5, draft_id=draft["id"])
    logger.info(f"approval msg sent (sid={msg.sid}) for draft {draft['id']}")
    return msg.sid


def send_text(body: str) -> str:
    """Send an arbitrary WhatsApp message to the creator (alerts, errors)."""
    if settings.no_whatsapp:
        logger.info(f"[no-whatsapp] would send: {body[:120]}")
        return "skipped"
    msg = _twilio().messages.create(
        from_=settings.twilio_whatsapp_from,
        to=settings.creator_whatsapp_to,
        body=body,
    )
    return msg.sid


def handle_inbound(from_number: str, body: str) -> dict:
    """
    Parse an inbound WhatsApp reply. Returns {action, draft_id, notes}.

    Recognized:
        "1"             -> approve latest pending draft
        "2 some text"   -> edit latest pending draft with feedback
        "3"             -> reject latest pending draft
    """
    body = (body or "").strip()
    if from_number.strip() != settings.creator_whatsapp_to.strip():
        logger.warning(f"ignoring inbound from non-creator: {from_number}")
        return {"action": "ignored", "reason": "wrong_sender"}

    draft = state.latest_pending_draft()
    if not draft:
        return {"action": "ignored", "reason": "no_pending_draft"}

    state.record_approval(draft["id"], body)
    state.log_cost("whatsapp_inbound", usd_cents=0.5, draft_id=draft["id"])

    if body.startswith("1"):
        state.update_draft_status(draft["id"], "APPROVED")
        send_text(f"✅ Draft {draft['id']} approved. Publishing at {draft['scheduled_at']}.")
        return {"action": "approved", "draft_id": draft["id"]}

    if body.startswith("2"):
        notes = body[1:].strip() or "(no notes)"
        state.update_draft_status(draft["id"], "EDITING", edit_notes=notes)
        send_text(f"✏️ Got it. Re-writing draft {draft['id']} with your feedback…")
        return {"action": "edit", "draft_id": draft["id"], "notes": notes}

    if body.startswith("3"):
        state.update_draft_status(draft["id"], "REJECTED")
        send_text(f"🗑️ Draft {draft['id']} rejected.")
        return {"action": "rejected", "draft_id": draft["id"]}

    send_text("Didn't catch that. Reply 1 (approve), 2 <feedback> (edit), or 3 (reject).")
    return {"action": "unparsed", "draft_id": draft["id"]}
