"""
Google Drive folder watcher.

Polls a single folder (settings.gdrive_folder_id) and yields
unseen image/video files. Also downloads the binary content to
data/incoming/ so downstream modules don't need Drive again.

Estimated cost: $0 (Drive API is free for this volume).
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Iterator, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from src.config import settings
from src.logger import logger
from src import state

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
INCOMING_DIR = Path("data/incoming")
INCOMING_DIR.mkdir(parents=True, exist_ok=True)


def _credentials() -> Credentials:
    """Return refreshed credentials, prompting for OAuth on first run."""
    cred_path = Path(settings.google_credentials_path)
    token_path = Path(settings.google_token_path)
    creds: Optional[Credentials] = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not cred_path.exists():
                raise FileNotFoundError(
                    f"Google OAuth client file missing at {cred_path}. "
                    "Follow Phase 2 of README.md."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(cred_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
        os.chmod(token_path, 0o600)
    return creds


def _service():
    return build("drive", "v3", credentials=_credentials(), cache_discovery=False)


def list_folder(limit: int = 25) -> list[dict]:
    """List recent files in the watched folder (newest first)."""
    svc = _service()
    q = f"'{settings.gdrive_folder_id}' in parents and trashed = false"
    resp = svc.files().list(
        q=q,
        orderBy="modifiedTime desc",
        pageSize=limit,
        fields="files(id, name, mimeType, size, modifiedTime, webContentLink)",
    ).execute()
    return resp.get("files", [])


def _download(file_id: str, name: str) -> Path:
    """Download to data/incoming/<id>_<name> and return local path."""
    target = INCOMING_DIR / f"{file_id}_{name}"
    if target.exists():
        return target

    svc = _service()
    request = svc.files().get_media(fileId=file_id)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    target.write_bytes(buf.getvalue())
    logger.info(f"downloaded {name} -> {target}")
    return target


def poll_unseen() -> Iterator[dict]:
    """
    Yield dicts: {drive_id, name, mime, local_path} for each NEW media file.

    Side effect: marks each file as seen in state.db. Re-running is safe.
    """
    state.init_db()
    files = list_folder(limit=50)
    for f in files:
        fid = f["id"]
        mime = f.get("mimeType", "")
        if not (mime.startswith("image/") or mime.startswith("video/")):
            continue
        if state.is_seen(fid):
            continue
        local = _download(fid, f["name"])
        state.mark_seen(fid, f["name"], mime)
        yield {
            "drive_id": fid,
            "name": f["name"],
            "mime": mime,
            "local_path": str(local),
            "web_content_link": f.get("webContentLink"),
        }


def smoke() -> str:
    files = list_folder(limit=3)
    return f"ok — {len(files)} files visible in folder"
