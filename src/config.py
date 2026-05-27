"""
Centralized configuration loader.

Reads, in increasing precedence:
    1. defaults declared in the Settings model
    2. config/config.yaml (non-secret runtime knobs)
    3. .env (secrets and per-machine overrides)
    4. process environment variables
    5. CLI flags (applied by main.py after import)

A boot-time validation pass via pydantic guarantees that every consumer
of `settings` receives a fully typed, complete configuration object.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Load .env once, as early as possible.
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)


# --------------------------------------------------------------------------
# YAML sub-models
# --------------------------------------------------------------------------
class PostingConfig(BaseModel):
    min_hours_ahead: int = 1
    max_hours_ahead: int = 48
    blackout_hours: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5])
    timezone: str = "Asia/Kolkata"


class AIConfig(BaseModel):
    vision_model: str = "claude-sonnet-4-6"
    text_model: str = "claude-sonnet-4-6"
    max_tokens: int = 1024
    max_concurrency: int = 2


class ApprovalConfig(BaseModel):
    retry_after_minutes: int = 60
    auto_cancel_after_hours: int = 24


class LimitsConfig(BaseModel):
    max_posts_per_day: int = 3
    min_hours_between_posts: int = 3


class TrendResearchConfig(BaseModel):
    enabled: bool = True
    sources: List[str] = Field(default_factory=lambda: ["serpapi", "apify"])
    cache_ttl_minutes: int = 360


# --------------------------------------------------------------------------
# Top-level settings
# --------------------------------------------------------------------------
class Settings(BaseSettings):
    """Validated, typed runtime configuration."""

    # --- secrets (from .env / env vars) ---
    anthropic_api_key: str = Field(..., alias="ANTHROPIC_API_KEY")

    gdrive_folder_id: str = Field(..., alias="GDRIVE_FOLDER_ID")
    google_credentials_path: str = Field("secrets/credentials.json", alias="GOOGLE_CREDENTIALS_PATH")
    google_token_path: str = Field("secrets/token.json", alias="GOOGLE_TOKEN_PATH")

    ig_user_id: Optional[str] = Field(None, alias="IG_USER_ID")
    ig_long_lived_token: Optional[str] = Field(None, alias="IG_LONG_LIVED_TOKEN")
    meta_app_id: Optional[str] = Field(None, alias="META_APP_ID")
    meta_app_secret: Optional[str] = Field(None, alias="META_APP_SECRET")

    twilio_account_sid: str = Field(..., alias="TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = Field(..., alias="TWILIO_AUTH_TOKEN")
    twilio_whatsapp_from: str = Field("whatsapp:+14155238886", alias="TWILIO_WHATSAPP_FROM")
    creator_whatsapp_to: str = Field(..., alias="CREATOR_WHATSAPP_TO")
    twilio_template_sid: Optional[str] = Field(None, alias="TWILIO_TEMPLATE_SID")

    apify_token: Optional[str] = Field(None, alias="APIFY_TOKEN")
    serpapi_key: Optional[str] = Field(None, alias="SERPAPI_KEY")

    webhook_public_url: Optional[str] = Field(None, alias="WEBHOOK_PUBLIC_URL")
    webhook_port: int = Field(5000, alias="WEBHOOK_PORT")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    # --- non-secret (from config.yaml) ---
    poll_interval_seconds: int = 300
    niche: str = "handmade-fashion"
    brand_voice: str = "warm, confident, india-first"
    default_cta: str = "DM to order — link in bio."
    hashtag_count: int = 18

    posting: PostingConfig = PostingConfig()
    ai: AIConfig = AIConfig()
    approval: ApprovalConfig = ApprovalConfig()
    limits: LimitsConfig = LimitsConfig()
    trend_research: TrendResearchConfig = TrendResearchConfig()

    # --- runtime CLI flags (set by main.py) ---
    dry_run: bool = False
    no_whatsapp: bool = False

    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # ---- validation ----
    @field_validator("hashtag_count")
    @classmethod
    def _cap_hashtags(cls, v: int) -> int:
        if not 1 <= v <= 30:
            raise ValueError("hashtag_count must be in [1, 30]")
        return v

    @field_validator("ig_long_lived_token")
    @classmethod
    def _ig_token_shape(cls, v: Optional[str]) -> Optional[str]:
        if v and not v.startswith("EAA"):
            raise ValueError("IG_LONG_LIVED_TOKEN should start with 'EAA'")
        return v


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the validated singleton settings instance."""
    yaml_data = _load_yaml(ROOT / "config" / "config.yaml")
    # Merge yaml into environment so pydantic-settings picks it up via defaults.
    # We pass yaml values via kwargs to Settings(), with env taking precedence.
    env_overrides = {k: os.environ[k] for k in os.environ}
    return Settings(**yaml_data, **{k.lower(): v for k, v in env_overrides.items() if k.lower() in Settings.model_fields})


# Convenience singleton for `from src.config import settings`.
settings: Settings = get_settings()
