"""
SQLite state layer.

Single source of truth for everything between pipeline runs:
    - which Drive files have been seen
    - draft posts + scheduling + approval status
    - published-post analytics history
    - per-API rate-limit counters
    - per-post cost log

All access goes through this module so the rest of the codebase
never sees raw SQL.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from src.logger import logger

DB_PATH = Path("data") / "state.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_files (
    drive_file_id    TEXT PRIMARY KEY,
    file_name        TEXT NOT NULL,
    mime_type        TEXT,
    seen_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analyses (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    drive_file_id    TEXT NOT NULL UNIQUE,
    payload_json     TEXT NOT NULL,
    created_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trends (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    niche            TEXT NOT NULL,
    payload_json     TEXT NOT NULL,
    fetched_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drafts (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    drive_file_id    TEXT NOT NULL,
    drive_file_ids_json TEXT,               -- JSON array for multi-pic posts; NULL = use drive_file_id only
    local_path       TEXT NOT NULL,
    caption          TEXT NOT NULL,
    hashtags_json    TEXT NOT NULL,
    alt_text         TEXT,
    cta              TEXT,
    scheduled_at     TEXT NOT NULL,
    status           TEXT NOT NULL,        -- DRAFT | PENDING_APPROVAL | APPROVED | EDITING | REJECTED | PUBLISHED | FAILED
    edit_notes       TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id         INTEGER NOT NULL,
    reply_text       TEXT NOT NULL,
    received_at      TEXT NOT NULL,
    FOREIGN KEY(draft_id) REFERENCES drafts(id)
);

CREATE TABLE IF NOT EXISTS posts (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id              INTEGER NOT NULL,
    instagram_media_id    TEXT,
    container_id          TEXT,
    published_at          TEXT,
    permalink             TEXT,
    status                TEXT NOT NULL,
    error                 TEXT,
    FOREIGN KEY(draft_id) REFERENCES drafts(id)
);

CREATE TABLE IF NOT EXISTS metrics (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id               INTEGER NOT NULL,
    snapshot_at           TEXT NOT NULL,
    impressions           INTEGER,
    reach                 INTEGER,
    likes                 INTEGER,
    saves                 INTEGER,
    profile_visits        INTEGER,
    FOREIGN KEY(post_id) REFERENCES posts(id)
);

CREATE TABLE IF NOT EXISTS rate_limits (
    api              TEXT PRIMARY KEY,
    window_start     TEXT NOT NULL,
    calls_in_window  INTEGER NOT NULL,
    api_limit        INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS cost_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id         INTEGER,
    stage            TEXT NOT NULL,
    usd_cents        REAL NOT NULL,
    notes            TEXT,
    created_at       TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _conn():
    with _LOCK:
        c = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()


def init_db() -> None:
    """Create tables if missing. Safe to call repeatedly."""
    with _conn() as c:
        c.executescript(SCHEMA)
    logger.debug(f"state.db ready at {DB_PATH}")


# --- seen_files -----------------------------------------------------------
def mark_seen(drive_file_id: str, file_name: str, mime_type: str) -> None:
    with _conn() as c:
        c.execute(
            "INSERT OR IGNORE INTO seen_files(drive_file_id, file_name, mime_type, seen_at) "
            "VALUES (?, ?, ?, ?)",
            (drive_file_id, file_name, mime_type, _now()),
        )


def is_seen(drive_file_id: str) -> bool:
    with _conn() as c:
        row = c.execute(
            "SELECT 1 FROM seen_files WHERE drive_file_id = ?", (drive_file_id,)
        ).fetchone()
        return row is not None


# --- analyses -------------------------------------------------------------
def save_analysis(drive_file_id: str, payload: dict) -> None:
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO analyses(drive_file_id, payload_json, created_at) "
            "VALUES (?, ?, ?)",
            (drive_file_id, json.dumps(payload), _now()),
        )


# --- drafts ---------------------------------------------------------------
def create_draft(
    drive_file_id: str,
    local_path: str,
    caption: str,
    hashtags: list[str],
    alt_text: str,
    cta: str,
    scheduled_at: datetime,
    drive_file_ids: Optional[list[str]] = None,
) -> int:
    with _conn() as c:
        cur = c.execute(
            """INSERT INTO drafts
               (drive_file_id, drive_file_ids_json, local_path, caption, hashtags_json, alt_text, cta,
                scheduled_at, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?)""",
            (
                drive_file_id,
                json.dumps(drive_file_ids) if drive_file_ids else None,
                local_path,
                caption,
                json.dumps(hashtags),
                alt_text,
                cta,
                scheduled_at.isoformat(),
                _now(),
                _now(),
            ),
        )
        return int(cur.lastrowid)


def update_draft_status(draft_id: int, status: str, **fields: Any) -> None:
    sets = ["status = ?", "updated_at = ?"]
    vals: list[Any] = [status, _now()]
    for k, v in fields.items():
        sets.append(f"{k} = ?")
        vals.append(v)
    vals.append(draft_id)
    with _conn() as c:
        c.execute(f"UPDATE drafts SET {', '.join(sets)} WHERE id = ?", vals)


def get_draft(draft_id: int) -> Optional[dict]:
    with _conn() as c:
        row = c.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        return dict(row) if row else None


def latest_pending_draft() -> Optional[dict]:
    with _conn() as c:
        row = c.execute(
            "SELECT * FROM drafts WHERE status = 'PENDING_APPROVAL' "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None


def add_files_to_draft(draft_id: int, file_ids: list[str]) -> None:
    """Add additional files to a draft (for multi-pic posts)."""
    draft = get_draft(draft_id)
    if not draft:
        return

    current_ids = json.loads(draft["drive_file_ids_json"]) if draft["drive_file_ids_json"] else [draft["drive_file_id"]]
    all_ids = list(set(current_ids + file_ids))

    with _conn() as c:
        c.execute(
            "UPDATE drafts SET drive_file_ids_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(all_ids), _now(), draft_id),
        )


def get_draft_file_ids(draft: dict) -> list[str]:
    """Get all file IDs from a draft (handles both single and multi-pic)."""
    if draft.get("drive_file_ids_json"):
        return json.loads(draft["drive_file_ids_json"])
    return [draft["drive_file_id"]]


def posts_published_today_count() -> int:
    today = datetime.now(timezone.utc).date().isoformat()
    with _conn() as c:
        (n,) = c.execute(
            "SELECT COUNT(*) FROM posts WHERE substr(published_at, 1, 10) = ?",
            (today,),
        ).fetchone()
        return int(n)


# --- approvals ------------------------------------------------------------
def record_approval(draft_id: int, reply_text: str) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO approvals(draft_id, reply_text, received_at) VALUES (?, ?, ?)",
            (draft_id, reply_text, _now()),
        )


# --- posts ----------------------------------------------------------------
def create_post(draft_id: int, container_id: str) -> int:
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO posts(draft_id, container_id, status) VALUES (?, ?, 'CONTAINER_CREATED')",
            (draft_id, container_id),
        )
        return int(cur.lastrowid)


def mark_post_published(post_id: int, media_id: str, permalink: str) -> None:
    with _conn() as c:
        c.execute(
            "UPDATE posts SET instagram_media_id = ?, permalink = ?, "
            "published_at = ?, status = 'PUBLISHED' WHERE id = ?",
            (media_id, permalink, _now(), post_id),
        )


def mark_post_failed(post_id: int, err: str) -> None:
    with _conn() as c:
        c.execute(
            "UPDATE posts SET status = 'FAILED', error = ? WHERE id = ?",
            (err, post_id),
        )


# --- metrics --------------------------------------------------------------
def save_metrics(post_id: int, metrics: dict) -> None:
    with _conn() as c:
        c.execute(
            """INSERT INTO metrics
               (post_id, snapshot_at, impressions, reach, likes, saves, profile_visits)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                post_id,
                _now(),
                metrics.get("impressions"),
                metrics.get("reach"),
                metrics.get("likes"),
                metrics.get("saved") or metrics.get("saves"),
                metrics.get("profile_visits"),
            ),
        )


# --- cost log -------------------------------------------------------------
def log_cost(stage: str, usd_cents: float, draft_id: Optional[int] = None, notes: str = "") -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO cost_log(draft_id, stage, usd_cents, notes, created_at) VALUES (?, ?, ?, ?, ?)",
            (draft_id, stage, usd_cents, notes, _now()),
        )


# --- rate limits ----------------------------------------------------------
def check_rate_limit(api: str, limit: int, window_seconds: int = 3600) -> bool:
    """Return True if call is allowed. Caller increments via `record_call`."""
    now = datetime.now(timezone.utc)
    with _conn() as c:
        row = c.execute("SELECT * FROM rate_limits WHERE api = ?", (api,)).fetchone()
        if not row:
            return True
        window_start = datetime.fromisoformat(row["window_start"])
        if (now - window_start).total_seconds() > window_seconds:
            return True
        return int(row["calls_in_window"]) < int(0.9 * limit)


def record_call(api: str, limit: int, window_seconds: int = 3600) -> None:
    now = datetime.now(timezone.utc)
    with _conn() as c:
        row = c.execute("SELECT * FROM rate_limits WHERE api = ?", (api,)).fetchone()
        if not row or (now - datetime.fromisoformat(row["window_start"])).total_seconds() > window_seconds:
            c.execute(
                "INSERT OR REPLACE INTO rate_limits(api, window_start, calls_in_window, api_limit) "
                "VALUES (?, ?, 1, ?)",
                (api, now.isoformat(), limit),
            )
        else:
            c.execute(
                "UPDATE rate_limits SET calls_in_window = calls_in_window + 1 WHERE api = ?",
                (api,),
            )


__all__ = [
    "init_db",
    "mark_seen", "is_seen",
    "save_analysis",
    "create_draft", "update_draft_status", "get_draft", "latest_pending_draft",
    "add_files_to_draft", "get_draft_file_ids",
    "posts_published_today_count",
    "record_approval",
    "create_post", "mark_post_published", "mark_post_failed",
    "save_metrics",
    "log_cost",
    "check_rate_limit", "record_call",
]
