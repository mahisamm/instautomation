"""
Exchanges a short-lived Meta user token for a 60-day long-lived token,
then fetches the connected IG_USER_ID and writes both to .env.

Usage:
    python scripts/setup_instagram.py --short-token "<paste>"
    python scripts/setup_instagram.py --refresh             # refresh existing long-lived
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

import requests

from src.config import settings


ENV_PATH = Path(".env")


def _set_env(key: str, value: str) -> None:
    if not ENV_PATH.exists():
        ENV_PATH.write_text("", encoding="utf-8")
    text = ENV_PATH.read_text(encoding="utf-8")
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(f"{key}={value}", text)
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        text += f"{key}={value}\n"
    ENV_PATH.write_text(text, encoding="utf-8")


def exchange(short_token: str) -> str:
    if not (settings.meta_app_id and settings.meta_app_secret):
        raise SystemExit("META_APP_ID and META_APP_SECRET must be set in .env first.")
    r = requests.get(
        "https://graph.facebook.com/v21.0/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": settings.meta_app_id,
            "client_secret": settings.meta_app_secret,
            "fb_exchange_token": short_token,
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def find_ig_user_id(token: str) -> str:
    """
    Walk: /me/accounts (FB pages) → pick first page with instagram_business_account.
    """
    r = requests.get(
        "https://graph.facebook.com/v21.0/me/accounts",
        params={
            "fields": "id,name,instagram_business_account",
            "access_token": token,
        },
        timeout=15,
    )
    r.raise_for_status()
    for page in r.json().get("data", []):
        if page.get("instagram_business_account"):
            return page["instagram_business_account"]["id"]
    raise SystemExit("No FB Page with a linked IG Business account was found.")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--short-token", help="Short-lived user token from Graph API Explorer")
    p.add_argument("--refresh", action="store_true", help="Refresh the long-lived token using itself")
    args = p.parse_args()

    if args.refresh:
        if not settings.ig_long_lived_token:
            raise SystemExit("No existing IG_LONG_LIVED_TOKEN to refresh.")
        long_token = exchange(settings.ig_long_lived_token)
    elif args.short_token:
        long_token = exchange(args.short_token)
    else:
        raise SystemExit("Pass --short-token or --refresh.")

    ig_id = find_ig_user_id(long_token)

    _set_env("IG_LONG_LIVED_TOKEN", long_token)
    _set_env("IG_USER_ID", ig_id)
    print(f"OK — IG_USER_ID={ig_id}, token written to .env (length={len(long_token)})")


if __name__ == "__main__":
    main()
