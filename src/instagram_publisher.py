"""
Instagram Graph API publisher.

Two-step publish:
    1. POST /{ig-user-id}/media          → creation_id (container)
    2. POST /{ig-user-id}/media_publish  → media_id    (the actual post)

The media must be served from a publicly reachable HTTPS URL.
Drive supports this via `webContentLink` once a file's permission is set
to `anyone with the link can view`.

Per-call cost: $0 (Graph API is free; bandwidth absorbed by Meta).
"""

from __future__ import annotations

import json
import time
from typing import Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.logger import logger
from src import state

GRAPH = "https://graph.facebook.com/v21.0"


def whoami() -> dict:
    """Quick sanity check — returns {id, username}."""
    r = requests.get(
        f"{GRAPH}/{settings.ig_user_id}",
        params={"fields": "id,username", "access_token": settings.ig_long_lived_token},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()


def _build_caption(caption: str, hashtags: list[str], cta: str) -> str:
    tags = " ".join(f"#{t}" for t in hashtags)
    parts = [caption.strip()]
    if cta and cta not in caption:
        parts.append(cta.strip())
    parts.append(tags)
    return "\n\n".join(p for p in parts if p)[:2200]


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=20))
def _create_container(media_url: str, caption: str, is_video: bool) -> str:
    params = {
        "caption": caption,
        "access_token": settings.ig_long_lived_token,
    }
    if is_video:
        params["media_type"] = "VIDEO"
        params["video_url"] = media_url
    else:
        params["image_url"] = media_url

    r = requests.post(f"{GRAPH}/{settings.ig_user_id}/media", data=params, timeout=30)
    if r.status_code >= 400:
        logger.error(f"container create failed: {r.status_code} {r.text}")
    r.raise_for_status()
    cid = r.json()["id"]
    state.record_call("ig_graph", 200)
    return cid


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=20))
def _create_carousel_container(media_items: list[dict], caption: str) -> str:
    """Create carousel (multi-pic) post. media_items = [{url, is_video}, ...]."""
    children = []
    for idx, item in enumerate(media_items):
        params = {
            "access_token": settings.ig_long_lived_token,
        }
        if item["is_video"]:
            params["media_type"] = "VIDEO"
            params["video_url"] = item["url"]
        else:
            params["image_url"] = item["url"]

        r = requests.post(f"{GRAPH}/{settings.ig_user_id}/media", data=params, timeout=30)
        if r.status_code >= 400:
            logger.error(f"carousel item {idx} create failed: {r.status_code} {r.text}")
        r.raise_for_status()
        children.append(r.json()["id"])
        logger.info(f"carousel item {idx}/{len(media_items)} created: {children[-1]}")

    params = {
        "media_type": "CAROUSEL",
        "children": ",".join(children),
        "caption": caption,
        "access_token": settings.ig_long_lived_token,
    }
    r = requests.post(f"{GRAPH}/{settings.ig_user_id}/media", data=params, timeout=30)
    if r.status_code >= 400:
        logger.error(f"carousel create failed: {r.status_code} {r.text}")
    r.raise_for_status()
    cid = r.json()["id"]
    state.record_call("ig_graph", 200)
    return cid


def _wait_container_ready(container_id: str, max_wait_s: int = 120) -> None:
    """Videos need to finish IG-side processing before publish."""
    deadline = time.time() + max_wait_s
    while time.time() < deadline:
        r = requests.get(
            f"{GRAPH}/{container_id}",
            params={"fields": "status_code", "access_token": settings.ig_long_lived_token},
            timeout=10,
        )
        status = r.json().get("status_code", "")
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise RuntimeError(f"container {container_id} processing failed")
        time.sleep(3)
    raise TimeoutError(f"container {container_id} not ready after {max_wait_s}s")


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=20))
def _publish(container_id: str) -> dict:
    r = requests.post(
        f"{GRAPH}/{settings.ig_user_id}/media_publish",
        data={"creation_id": container_id, "access_token": settings.ig_long_lived_token},
        timeout=30,
    )
    r.raise_for_status()
    state.record_call("ig_graph", 200)
    return r.json()


def publish_draft(draft_id: int) -> dict:
    """Publish an APPROVED draft. Returns {media_id, permalink}."""
    draft = state.get_draft(draft_id)
    if not draft:
        raise ValueError(f"no draft {draft_id}")
    if draft["status"] != "APPROVED":
        raise ValueError(f"draft {draft_id} is {draft['status']}, not APPROVED")

    hashtags = json.loads(draft["hashtags_json"])
    caption = _build_caption(draft["caption"], hashtags, draft.get("cta") or "")

    from googleapiclient.discovery import build
    from src.drive_watcher import _credentials  # type: ignore

    svc = build("drive", "v3", credentials=_credentials(), cache_discovery=False)

    file_ids = state.get_draft_file_ids(draft)
    is_multi = len(file_ids) > 1

    if settings.dry_run:
        logger.warning(f"[dry-run] would publish draft {draft_id} with {len(file_ids)} file(s)")
        return {"media_id": "dryrun", "permalink": "", "container_id": "dryrun"}

    if state.posts_published_today_count() >= settings.limits.max_posts_per_day:
        raise RuntimeError("daily post limit reached")

    if is_multi:
        media_items = []
        has_video = False
        for fid in file_ids:
            f = svc.files().get(fileId=fid, fields="webContentLink, mimeType").execute()
            is_video = f.get("mimeType", "").startswith("video/")
            has_video = has_video or is_video
            media_items.append({"url": f["webContentLink"], "is_video": is_video})

        container_id = _create_carousel_container(media_items, caption)
        post_id = state.create_post(draft_id, container_id)
        try:
            if has_video:
                _wait_container_ready(container_id)
            pub = _publish(container_id)
            media_id = pub["id"]

            permalink = ""
            try:
                r = requests.get(
                    f"{GRAPH}/{media_id}",
                    params={"fields": "permalink", "access_token": settings.ig_long_lived_token},
                    timeout=10,
                )
                permalink = r.json().get("permalink", "")
            except Exception:
                pass

            state.mark_post_published(post_id, media_id, permalink)
            state.update_draft_status(draft_id, "PUBLISHED")
            logger.info(f"published draft {draft_id} (carousel) → {permalink}")
            return {"media_id": media_id, "permalink": permalink, "container_id": container_id}
        except Exception as e:
            state.mark_post_failed(post_id, str(e))
            state.update_draft_status(draft_id, "FAILED")
            raise
    else:
        f = svc.files().get(fileId=file_ids[0], fields="webContentLink, mimeType").execute()
        media_url = f["webContentLink"]
        is_video = f.get("mimeType", "").startswith("video/")

        container_id = _create_container(media_url, caption, is_video)
        post_id = state.create_post(draft_id, container_id)
        try:
            if is_video:
                _wait_container_ready(container_id)
            pub = _publish(container_id)
            media_id = pub["id"]

            permalink = ""
            try:
                r = requests.get(
                    f"{GRAPH}/{media_id}",
                    params={"fields": "permalink", "access_token": settings.ig_long_lived_token},
                    timeout=10,
                )
                permalink = r.json().get("permalink", "")
            except Exception:
                pass

            state.mark_post_published(post_id, media_id, permalink)
            state.update_draft_status(draft_id, "PUBLISHED")
            logger.info(f"published draft {draft_id} → {permalink}")
            return {"media_id": media_id, "permalink": permalink, "container_id": container_id}
        except Exception as e:
            state.mark_post_failed(post_id, str(e))
            state.update_draft_status(draft_id, "FAILED")
            raise
