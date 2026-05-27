"""
Pipeline orchestrator.

Two responsibilities:
    1. Run the discovery → analysis → caption → schedule → preview pipeline.
    2. Host the Flask webhook that receives Twilio inbound messages and
       triggers either publish (on APPROVE) or re-generation (on EDIT).

Designed to be called from main.py in either --once or --daemon mode.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, request

from src.config import settings
from src.logger import logger, setup_logging
from src import (
    state,
    drive_watcher,
    content_analyzer,
    trend_research,
    caption_generator,
    time_optimizer,
    profile_optimizer,
    whatsapp_approval,
    instagram_publisher,
    analytics_logger,
)


_scheduler: Optional[BackgroundScheduler] = None


def _extract_file_base(filename: str) -> str:
    """Extract base name from filename. e.g., 'artwork_1.png' -> 'artwork'."""
    import re
    base = Path(filename).stem
    base = re.sub(r'[_\-]?\d+$', '', base)
    return base.lower()


def _find_matching_draft(filename: str) -> Optional[dict]:
    """Find pending draft with matching artwork (same base name)."""
    base = _extract_file_base(filename)
    if not base or len(base) < 3:
        return None

    pending = state.latest_pending_draft()
    if not pending or pending["status"] != "PENDING_APPROVAL":
        return None

    pending_base = _extract_file_base(Path(pending["local_path"]).name)
    if base == pending_base:
        return pending

    return None


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------
def _read_brief(local_path: str) -> str:
    """Look for a sibling `brief.txt` in the same Drive folder (downloaded)."""
    p = Path(local_path).parent / "brief.txt"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def process_file(file_event: dict) -> Optional[int]:
    """End-to-end for a single Drive file. Returns draft_id (or None on skip)."""
    logger.info(f"processing {file_event['name']}")

    matching = _find_matching_draft(file_event["name"])
    if matching:
        logger.info(f"found matching pending draft {matching['id']} for {file_event['name']}")
        state.add_files_to_draft(matching["id"], [file_event["drive_id"]])
        whatsapp_approval.send_text(
            f"📸 Added {file_event['name']} to draft {matching['id']} — will be a multi-pic post."
        )
        return matching["id"]

    if file_event["mime"].startswith("video/"):
        pass

    brief = _read_brief(file_event["local_path"])
    analysis = content_analyzer.analyze(file_event["local_path"], brief=brief)
    state.save_analysis(file_event["drive_id"], analysis)

    trends = trend_research.research(niche=analysis.get("niche") or settings.niche)
    draft_payload = caption_generator.generate(analysis, trends, brief=brief)

    when = time_optimizer.pick_optimal_slot()
    draft_id = state.create_draft(
        drive_file_id=file_event["drive_id"],
        local_path=file_event["local_path"],
        caption=draft_payload["caption"],
        hashtags=draft_payload["hashtags"],
        alt_text=draft_payload["alt_text"],
        cta=draft_payload["cta"],
        scheduled_at=when,
        drive_file_ids=[file_event["drive_id"]],
    )

    audit = profile_optimizer.audit()
    draft_row = state.get_draft(draft_id)
    assert draft_row is not None
    whatsapp_approval.send_preview(draft_row, audit.get("warnings", []))

    _schedule_publish(draft_id, when)
    _schedule_reminder(draft_id, when)
    return draft_id


def regenerate_from_feedback(draft_id: int) -> None:
    """Re-run caption generator with creator's edit notes."""
    draft = state.get_draft(draft_id)
    if not draft:
        return
    notes = draft.get("edit_notes") or ""
    analysis = {}
    trends = trend_research.research()
    new = caption_generator.generate(analysis, trends, feedback=notes, draft_id=draft_id)

    state.update_draft_status(
        draft_id,
        "DRAFT",
        caption=new["caption"],
    )
    import json as _json
    from src.state import _conn, _now  # type: ignore

    with _conn() as c:
        c.execute(
            "UPDATE drafts SET hashtags_json = ?, alt_text = ?, cta = ?, "
            "updated_at = ? WHERE id = ?",
            (_json.dumps(new["hashtags"]), new["alt_text"], new["cta"], _now(), draft_id),
        )

    audit = profile_optimizer.audit()
    fresh = state.get_draft(draft_id)
    assert fresh is not None

    scheduled_at = datetime.fromisoformat(fresh["scheduled_at"])
    _schedule_reminder(draft_id, scheduled_at)

    whatsapp_approval.send_preview(fresh, audit.get("warnings", []))


# --------------------------------------------------------------------------
# Scheduling
# --------------------------------------------------------------------------
def _schedule_reminder(draft_id: int, when: datetime) -> None:
    """Schedule a reminder 10 min before publish time if still awaiting approval."""
    sched = _get_scheduler()
    reminder_time = when - timedelta(minutes=10)
    job_id = f"reminder-{draft_id}"
    try:
        sched.remove_job(job_id)
    except Exception:
        pass
    sched.add_job(
        _send_reminder,
        trigger="date",
        run_date=reminder_time,
        args=[draft_id],
        id=job_id,
        replace_existing=True,
    )
    logger.info(f"reminder scheduled for draft {draft_id} at {reminder_time.isoformat()}")


def _schedule_publish(draft_id: int, when: datetime) -> None:
    sched = _get_scheduler()
    job_id = f"publish-{draft_id}"
    try:
        sched.remove_job(job_id)
    except Exception:
        pass
    sched.add_job(
        _try_publish,
        trigger="date",
        run_date=when,
        args=[draft_id],
        id=job_id,
        replace_existing=True,
    )
    logger.info(f"draft {draft_id} scheduled at {when.isoformat()}")


def _send_reminder(draft_id: int) -> None:
    """Send approval reminder if draft still pending."""
    draft = state.get_draft(draft_id)
    if not draft:
        return
    if draft["status"] != "PENDING_APPROVAL":
        return
    whatsapp_approval.send_text(
        f"⏰ Reminder: draft {draft_id} posts in ~10 min. Still need approval (1=yes, 3=no)."
    )


def _try_publish(draft_id: int) -> None:
    draft = state.get_draft(draft_id)
    if not draft:
        return
    if draft["status"] != "APPROVED":
        logger.warning(f"draft {draft_id} not approved at fire time ({draft['status']}); skipping")
        whatsapp_approval.send_text(
            f"⏰ Skipped publishing draft {draft_id} — still {draft['status']}."
        )
        return
    try:
        result = instagram_publisher.publish_draft(draft_id)
        whatsapp_approval.send_text(
            f"📣 Posted! {result.get('permalink') or result.get('media_id')}"
        )
        # Schedule analytics snapshots.
        sched = _get_scheduler()
        for offset_h, label in [(1, "1h"), (24, "24h"), (24 * 7, "7d")]:
            sched.add_job(
                analytics_logger.snapshot,
                trigger="date",
                run_date=datetime.now(pytz.UTC) + timedelta(hours=offset_h),
                args=[result["media_id"], draft_id],
                id=f"metrics-{draft_id}-{label}",
                replace_existing=True,
            )
    except Exception as e:
        logger.error(f"publish failed for draft {draft_id}: {e}")
        whatsapp_approval.send_text(f"❌ Publish failed for draft {draft_id}: {e}")


def _get_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler(timezone=pytz.timezone(settings.posting.timezone))
        _scheduler.start()
    return _scheduler


# --------------------------------------------------------------------------
# Daemon loop + webhook
# --------------------------------------------------------------------------
def _poll_cycle() -> None:
    for event in drive_watcher.poll_unseen():
        try:
            process_file(event)
        except Exception as e:
            logger.exception(f"process_file failed for {event.get('name')}: {e}")
            whatsapp_approval.send_text(f"⚠️ Pipeline error: {e}")


def build_app() -> Flask:
    app = Flask(__name__)

    @app.post("/webhook/twilio")
    def twilio_in():
        from_ = request.form.get("From", "")
        body = request.form.get("Body", "")
        logger.info(f"inbound from {from_}: {body!r}")
        result = whatsapp_approval.handle_inbound(from_, body)
        if result.get("action") == "edit":
            try:
                regenerate_from_feedback(result["draft_id"])
            except Exception as e:
                logger.exception(f"regenerate failed: {e}")
                whatsapp_approval.send_text(f"⚠️ Could not regenerate: {e}")
        return ("", 204)

    @app.get("/health")
    def health():
        return {"ok": True, "pending": state.latest_pending_draft() is not None}

    return app


def run_once() -> None:
    setup_logging()
    state.init_db()
    _poll_cycle()


def run_daemon() -> None:
    setup_logging()
    state.init_db()
    sched = _get_scheduler()
    sched.add_job(
        _poll_cycle,
        trigger="interval",
        seconds=settings.poll_interval_seconds,
        id="drive-poll",
        replace_existing=True,
        next_run_time=datetime.now(pytz.UTC),  # fire once immediately
    )
    app = build_app()
    logger.info(f"daemon up; webhook on :{settings.webhook_port}")
    app.run(host="0.0.0.0", port=settings.webhook_port)
