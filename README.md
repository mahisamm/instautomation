# Instagram Growth Automation

End-to-end AI agent that ingests media from Google Drive, generates trend-aware captions/hashtags, optimizes the creator profile, schedules posts at peak-engagement times, gates every post behind a WhatsApp approval, and publishes to Instagram. Designed to grow followers and drive orders for small businesses and creators.

> Documentation note: this README is the single source of truth. Read sections in order (1 → 10). Each phase ends with a verification checklist.

---

## Table of Contents

1. [System Overview & Architecture](#1-system-overview--architecture)
2. [Prerequisites & Dependencies](#2-prerequisites--dependencies)
3. [Complete Project Structure](#3-complete-project-structure)
4. [Detailed Setup Instructions](#4-detailed-setup-instructions)
5. [Configuration Management](#5-configuration-management)
6. [Fully Documented Code](#6-fully-documented-code)
7. [API Integration Details](#7-api-integration-details)
8. [Complete Workflow Diagrams](#8-complete-workflow-diagrams)
9. [Comprehensive Troubleshooting](#9-comprehensive-troubleshooting)
10. [Security & Best Practices](#10-security--best-practices)

---

## 1. System Overview & Architecture

### 1.1 High-level block diagram

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         INSTAGRAM GROWTH AGENT                            │
└──────────────────────────────────────────────────────────────────────────┘

      ┌────────────────┐                       ┌────────────────────┐
      │  Creator uploads│                       │ Creator's WhatsApp │
      │  media to Drive │                       │   (approval UI)    │
      └───────┬────────┘                       └─────────┬──────────┘
              │ (image / video / brief.txt)              ▲
              ▼                                          │  approve / edit
   ┌─────────────────────┐                               │
   │  drive_watcher.py   │ poll every N min              │
   │  (Google Drive API) │                               │
   └─────────┬───────────┘                               │
             │ new file event                            │
             ▼                                          │
   ┌─────────────────────┐    ┌────────────────────┐    │
   │ content_analyzer.py │───▶│ trend_research.py  │    │
   │ (Claude Vision)     │    │ (Web + IG hashtag) │    │
   └─────────┬───────────┘    └─────────┬──────────┘    │
             │ subject, mood, niche      │ trending tags│
             ▼                           ▼              │
   ┌──────────────────────────────────────────────┐    │
   │ caption_generator (Claude Sonnet 4.6)         │    │
   │ → caption, hashtags, alt-text, CTA            │    │
   └─────────┬────────────────────────────────────┘    │
             ▼                                          │
   ┌─────────────────────┐    ┌────────────────────┐    │
   │ time_optimizer.py   │───▶│ profile_optimizer  │    │
   │ (IG Insights API)   │    │ (bio / link check) │    │
   └─────────┬───────────┘    └─────────┬──────────┘    │
             │ best slot                │ profile OK    │
             ▼                          ▼               │
   ┌──────────────────────────────────────────────┐    │
   │            orchestrator.py                    │    │
   │  builds PostDraft → writes to state.db        │    │
   └─────────┬────────────────────────────────────┘    │
             │ DRAFT_READY event                       │
             ▼                                          │
   ┌─────────────────────┐                              │
   │ whatsapp_approval.py│──────────────────────────────┘
   │     (Twilio)        │ sends preview + buttons
   └─────────┬───────────┘
             │ APPROVED at scheduled time
             ▼
   ┌─────────────────────┐
   │ instagram_publisher │── Graph API container + publish
   │       .py           │
   └─────────┬───────────┘
             │ post_id
             ▼
   ┌─────────────────────┐
   │ analytics_logger    │── stores reach / likes / orders attribution
   └─────────────────────┘
```

### 1.2 Data flow

| Step | Producer | Consumer | Payload | Storage |
|---|---|---|---|---|
| 1 | Creator | Drive folder | image/video + optional brief.txt | Google Drive |
| 2 | drive_watcher | content_analyzer | local file path + drive metadata | `data/incoming/` |
| 3 | content_analyzer | caption_generator | `{subject, mood, palette, niche, objects[]}` | sqlite `analyses` |
| 4 | trend_research | caption_generator | `{trending_hashtags[], trending_audio?, trending_formats[]}` | sqlite `trends` |
| 5 | caption_generator | orchestrator | `PostDraft{caption, hashtags, alt_text, cta}` | sqlite `drafts` |
| 6 | time_optimizer | orchestrator | `scheduled_at: datetime` | sqlite `drafts` |
| 7 | whatsapp_approval | creator | preview msg + approval button | Twilio logs |
| 8 | creator | webhook → orchestrator | `APPROVE` / `EDIT(text)` / `REJECT` | sqlite `approvals` |
| 9 | instagram_publisher | Instagram | container_id → media_id | sqlite `posts` |
| 10 | analytics_logger | dashboard | reach, likes, saves, profile_visits | sqlite `metrics` |

### 1.3 Component interactions (call sequence)

```
drive_watcher ──poll──▶ Google Drive API
       │
       └─emit NEW_FILE──▶ orchestrator
                              │
                              ├──▶ content_analyzer ──▶ Anthropic Messages API (vision)
                              ├──▶ trend_research   ──▶ Web search + Apify IG hashtag
                              ├──▶ caption_generator──▶ Anthropic Messages API (text)
                              ├──▶ time_optimizer   ──▶ IG Graph Insights API
                              ├──▶ profile_optimizer──▶ IG Graph /me?fields=biography
                              └──▶ whatsapp_approval──▶ Twilio REST API
                                       │
                                       └◀──webhook──── Twilio inbound (Flask)
                                                │
                                       on APPROVE
                                                ▼
                                       APScheduler ──at T── instagram_publisher
                                                                │
                                                                └──▶ Graph API /media + /media_publish
```

---

## 2. Prerequisites & Dependencies

### 2.1 Operating system

| OS | Status | Notes |
|---|---|---|
| Windows 10 / 11 | Supported (primary) | This guide assumes Windows. PowerShell 5.1+ |
| macOS 12+ | Supported | Replace `py` with `python3`, paths use `/` |
| Ubuntu 22.04 LTS+ | Supported (recommended for prod) | systemd unit provided |

### 2.2 Hardware

| Resource | Minimum | Recommended | Why |
|---|---|---|---|
| CPU | 2 cores | 4 cores | Image hashing + concurrent API calls |
| RAM | 2 GB | 4 GB | Pillow + ffmpeg on 4K video |
| Disk | 5 GB free | 20 GB free | Local cache of media + SQLite + logs |
| Network | 5 Mbps up | 25 Mbps up | Video upload to IG (≤ 100 MB / clip) |

### 2.3 Software

- **Python 3.11 or newer** — `py --version` must report 3.11+
- **Git** — for version control
- **ffmpeg** — required by `instagrapi`/video probing. Install via `winget install Gyan.FFmpeg` (Windows) or `brew install ffmpeg` (mac)
- **(Optional) ngrok** — to expose the WhatsApp webhook during local dev

### 2.4 API accounts (sign-up checklist)

| Service | Purpose | Free tier? | Setup link |
|---|---|---|---|
| Google Cloud | Drive API access | Yes (generous) | console.cloud.google.com |
| Meta for Developers | Instagram Graph API | Yes | developers.facebook.com |
| Facebook Page | Required to link IG Business | Yes | facebook.com/pages/create |
| Instagram Business/Creator account | Posting target | Yes | Convert in IG app: Settings → Account → Switch to Professional |
| Twilio | WhatsApp messaging | Trial $15 credit | twilio.com/try-twilio |
| Anthropic | Claude API (vision + text) | Pay-as-you-go | console.anthropic.com |
| (Optional) Apify | Instagram hashtag scraping | $5 free / month | apify.com |
| (Optional) SerpAPI | Web trend research | 100 calls free / month | serpapi.com |

### 2.5 Python dependencies

Pinned in `requirements.txt`. Highlights:

```
anthropic>=0.40.0           # Claude SDK
google-api-python-client    # Drive
google-auth-oauthlib
twilio>=9.0.0               # WhatsApp
requests                    # IG Graph API (kept lightweight)
apscheduler>=3.10           # cron-style scheduling
flask>=3.0                  # webhook receiver
python-dotenv>=1.0          # .env loader
pydantic>=2.6               # config validation
pillow                      # image probing
ffmpeg-python               # video probing
loguru                      # structured logs
```

---

## 3. Complete Project Structure

```
instagram-automation/
├── README.md                       # this file
├── requirements.txt                # pinned Python deps
├── .env.example                    # template — copy to .env
├── .env                            # SECRET — never commit (in .gitignore)
├── .gitignore
├── main.py                         # CLI entrypoint
│
├── config/
│   └── config.yaml                 # non-secret runtime config
│
├── src/
│   ├── __init__.py
│   ├── config.py                   # loads .env + yaml, validates with pydantic
│   ├── logger.py                   # loguru setup
│   ├── state.py                    # SQLite schema + DAO
│   │
│   ├── drive_watcher.py            # polls Google Drive folder
│   ├── content_analyzer.py         # Claude vision → subject/mood/niche
│   ├── trend_research.py           # web + IG hashtag trend lookup
│   ├── caption_generator.py        # Claude text → caption + hashtags + CTA
│   ├── time_optimizer.py           # IG Insights → best slot
│   ├── profile_optimizer.py        # bio / link / category audit
│   │
│   ├── whatsapp_approval.py        # Twilio send + inbound handler
│   ├── instagram_publisher.py      # Graph API container + publish
│   ├── analytics_logger.py         # post-publish metrics scrape
│   │
│   └── orchestrator.py             # event loop, ties everything together
│
├── scripts/                        # one-off setup helpers
│   ├── setup_google_oauth.py       # generates token.json from credentials.json
│   ├── setup_instagram.py          # exchanges short → long-lived token, prints IG_USER_ID
│   ├── test_whatsapp.py            # sends a test approval msg
│   └── run_once.py                 # single-shot pipeline run for debugging
│
├── data/                           # runtime data — gitignored
│   ├── incoming/                   # media downloaded from Drive
│   ├── processed/                  # after publish
│   └── state.db                    # SQLite
│
├── secrets/                        # gitignored
│   ├── credentials.json            # Google OAuth client
│   └── token.json                  # Google refresh token
│
├── logs/                           # gitignored — daily rotated
│
└── tests/
    └── test_smoke.py               # import + config validation
```

### 3.1 File responsibilities (one-liner each)

| File | Responsibility |
|---|---|
| `src/config.py` | Single read of `.env` + `config.yaml`, exposes typed `Settings` object. |
| `src/state.py` | All SQLite reads/writes. Single connection pool. |
| `src/drive_watcher.py` | Polls Drive every `poll_interval_seconds`, emits `NEW_FILE` for unseen IDs. |
| `src/content_analyzer.py` | Sends image to Claude vision, returns structured analysis. |
| `src/trend_research.py` | Looks up trending hashtags for a niche via web search + Apify. |
| `src/caption_generator.py` | Composes final caption + hashtag set, calibrated to niche. |
| `src/time_optimizer.py` | Reads last 30d insights, picks next-24h optimal slot. |
| `src/profile_optimizer.py` | Lints bio: CTA present? link present? category set? Returns warnings. |
| `src/whatsapp_approval.py` | Sends preview, parses inbound replies, updates approval state. |
| `src/instagram_publisher.py` | Two-step Graph API publish (create container → publish). |
| `src/analytics_logger.py` | 1h / 24h / 7d post-publish metrics snapshot. |
| `src/orchestrator.py` | Event dispatcher. Owns APScheduler. |

### 3.2 Access permissions

| Path | Mode (Unix) | ACL (Windows) | Why |
|---|---|---|---|
| `.env` | `600` | "Full" only for current user | Contains all secrets |
| `secrets/` | `700` | "Full" only for current user | OAuth tokens |
| `data/state.db` | `600` | "Full" only for current user | Contains creator-private analytics |
| `logs/` | `700` | "Full" only for current user | May contain redacted tokens on error |
| `src/`, `scripts/`, `config/` | `755` / read+exec | Standard | Code, read-only at runtime |

Windows: right-click → Properties → Security → Edit → remove `Users`, leave only your account + SYSTEM.

---

## 4. Detailed Setup Instructions

> Run phases in order. Each phase has a verification step. Do not proceed if verification fails.

### Phase 1 — Local environment

```powershell
# 1. Verify Python
py --version            # must be >= 3.11

# 2. Create venv
cd "C:\Users\mahendhar\OneDrive\Desktop\instagram automation"
py -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install deps
pip install -U pip
pip install -r requirements.txt

# 4. Install ffmpeg (Windows)
winget install Gyan.FFmpeg
ffmpeg -version         # verify
```

**Verify:** `python -c "import anthropic, twilio, googleapiclient, apscheduler, flask; print('OK')"`

### Phase 2 — Google Drive API

1. Go to https://console.cloud.google.com → New project → "instagram-automation".
2. **APIs & Services → Library** → enable **Google Drive API**.
3. **APIs & Services → OAuth consent screen** → External → fill app name + your email → add scope `https://www.googleapis.com/auth/drive.readonly` → add yourself as **Test user**.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID → Desktop app**.
5. Download JSON → save as `secrets/credentials.json`.
6. Run helper:

```powershell
python scripts/setup_google_oauth.py
```

A browser opens. Approve. `secrets/token.json` is written.

**Verify:** `python -c "from src.drive_watcher import list_folder; print(list_folder()[:3])"` — should print up to 3 file names from the configured folder.

### Phase 3 — Instagram Graph API

1. https://developers.facebook.com → My Apps → Create App → **Business** type.
2. Add product: **Instagram Graph API**.
3. Connect your Facebook **Page** (create one if needed) and link your IG Business account inside the Page settings.
4. In **Tools → Graph API Explorer**: pick your app, request permissions `instagram_basic`, `instagram_content_publish`, `pages_read_engagement`, `pages_show_list`, `instagram_manage_insights`.
5. Copy the **short-lived user access token**.
6. Run:

```powershell
python scripts/setup_instagram.py --short-token "<paste>"
```

The script exchanges it for a **60-day long-lived token**, fetches your `IG_USER_ID`, writes both to `.env`.

**Verify:**
```powershell
python -c "from src.instagram_publisher import whoami; print(whoami())"
# → {'id': '17841...', 'username': 'your_handle'}
```

### Phase 4 — Twilio WhatsApp

1. Sign up at twilio.com. From Console → copy **Account SID** + **Auth Token** → paste into `.env`.
2. Activate **WhatsApp Sandbox**: Console → Messaging → Try it out → Send a WhatsApp message.
3. From your personal WhatsApp send `join <two-words>` to `+1 415 523 8886` to opt-in.
4. Expose webhook locally:

```powershell
ngrok http 5000
```

5. In Twilio Sandbox settings → "When a message comes in" → paste `https://<your-ngrok>.ngrok-free.app/webhook/twilio`.

**Verify:**
```powershell
python scripts/test_whatsapp.py
# → SID printed; you receive a "Test approval ✅" message
```

### Phase 5 — Anthropic Claude

1. console.anthropic.com → Settings → API keys → Create key.
2. Paste into `.env` as `ANTHROPIC_API_KEY`.

**Verify:**
```powershell
python -c "from src.content_analyzer import smoke; print(smoke())"
# → "Claude reachable, model=claude-sonnet-4-6"
```

### Phase 6 — First end-to-end run

1. Drop a `.jpg` and an optional `brief.txt` into the Drive folder (ID configured in `.env`).
2. Run:

```powershell
python main.py --once
```

3. Within ~30 s your WhatsApp shows a preview message.
4. Reply `1` to approve.
5. At the scheduled slot the post goes live. Verify in Instagram app.

**Verify:** `data/state.db` has a row in `posts` with `instagram_media_id` populated.

### Phase 7 — Daemonize (production)

Windows — install as a Scheduled Task running at boot:

```powershell
schtasks /create /tn "IGAutomation" /tr "C:\path\to\.venv\Scripts\python.exe C:\path\to\main.py --daemon" /sc onstart /ru "%USERNAME%"
```

Linux — systemd unit at `/etc/systemd/system/igauto.service`:

```ini
[Unit]
Description=Instagram Growth Automation
After=network.target
[Service]
WorkingDirectory=/opt/instagram-automation
ExecStart=/opt/instagram-automation/.venv/bin/python main.py --daemon
Restart=always
User=igauto
[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now igauto
journalctl -u igauto -f
```

---

## 5. Configuration Management

### 5.1 Hierarchy (lowest → highest precedence)

1. Defaults in `src/config.py` (`Settings` pydantic model).
2. `config/config.yaml` — non-secret runtime knobs.
3. `.env` file — secrets + per-machine overrides.
4. Environment variables at process start — wins over `.env`.
5. CLI flags — wins over everything (e.g. `python main.py --dry-run`).

### 5.2 `.env` — secrets

```
# Anthropic
ANTHROPIC_API_KEY=sk-ant-...

# Google Drive
GDRIVE_FOLDER_ID=YOUR_DRIVE_FOLDER_ID
GOOGLE_CREDENTIALS_PATH=secrets/credentials.json
GOOGLE_TOKEN_PATH=secrets/token.json

# Instagram Graph API
IG_USER_ID=17841...
IG_LONG_LIVED_TOKEN=EAAG...
META_APP_ID=...
META_APP_SECRET=...

# Twilio
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=                # set after rotation
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
CREATOR_WHATSAPP_TO=whatsapp:+918096267553

# Optional services
APIFY_TOKEN=
SERPAPI_KEY=

# Webhook
WEBHOOK_PUBLIC_URL=               # ngrok URL or prod domain
WEBHOOK_PORT=5000
```

### 5.3 `config/config.yaml` — non-secret knobs

```yaml
poll_interval_seconds: 300        # Drive poll cadence
niche: "handmade-fashion"         # used by trend_research
brand_voice: "warm, confident, india-first"
default_cta: "DM to order — link in bio."
hashtag_count: 18                 # IG hard cap 30; 12-20 best
posting:
  min_hours_ahead: 1              # never schedule sooner
  max_hours_ahead: 48
  blackout_hours: [0, 1, 2, 3, 4, 5]   # local time
  timezone: "Asia/Kolkata"
ai:
  vision_model: "claude-sonnet-4-6"
  text_model: "claude-sonnet-4-6"
  max_tokens: 1024
approval:
  retry_after_minutes: 60         # nag creator if no reply
  auto_cancel_after_hours: 24
limits:
  max_posts_per_day: 3            # protect engagement rate
```

### 5.4 Validation

`src/config.py` uses **pydantic v2**. Boot fails fast with a readable error if:

- A required secret is missing.
- A token looks malformed (length / prefix).
- `posting.timezone` is not a valid TZ.
- `hashtag_count > 30`.

### 5.5 Adding a custom value

1. Add a typed field to the `Settings` model in `src/config.py`.
2. Add a default in `config.yaml` (or mark required).
3. Read it anywhere as `settings.your_field` — autocompleted, type-safe.

---

## 6. Fully Documented Code

Each module ships with a docstring at the top describing inputs, outputs, side effects, and an estimated **per-call cost** in USD. The orchestrator aggregates per-post cost into `data/state.db.cost_log` so you can see exact spend per post.

### 6.1 Cost model (per post, typical)

| Stage | API | Tokens / units | Unit price | Per-post cost |
|---|---|---|---|---|
| Vision analysis | Claude Sonnet 4.6 | ~1 image + 400 in + 250 out | $3 / MTok in, $15 / MTok out | ~$0.005 |
| Trend research | SerpAPI or free web | 1–2 queries | free tier | $0 |
| Caption generation | Claude Sonnet 4.6 | 800 in + 600 out | same | ~$0.012 |
| Best-time analysis | Meta Graph Insights | 1 call | free | $0 |
| Profile audit | Meta Graph | 1 call | free | $0 |
| WhatsApp send | Twilio | 1 outbound + 1 inbound | $0.005 / msg | ~$0.01 |
| IG publish | Meta Graph | 2 calls | free | $0 |
| **Total** | | | | **≈ $0.025 / post** |

At 3 posts/day → **~$2.30 / month** in API spend.

### 6.2 Algorithm — `time_optimizer.py`

```
def pick_optimal_slot(insights_30d, now, tz, blackout, min_h, max_h):
    """
    1. Bucket impressions by (weekday, hour) across last 30d.
    2. Compute mean impressions per bucket; smooth with 3-hour Gaussian.
    3. Filter to slots inside [now+min_h, now+max_h], skip blackout hours.
    4. Return the bucket with max smoothed mean.
    5. Fallback if <14 days of data: use community baseline
       (Tue/Wed/Thu 11:00 + 19:00 local).
    """
```

### 6.3 Algorithm — `caption_generator.py`

```
system_prompt =
    f"You are a {settings.brand_voice} social copywriter for the "
    f"{settings.niche} niche. Output strict JSON: "
    f"{{caption, hashtags[], alt_text, cta}}. "
    f"Caption ≤ 2200 chars. Hashtags ≤ {settings.hashtag_count}. "
    f"Mix 40% high-volume + 40% mid + 20% niche/branded tags. "
    f"CTA must drive DMs or link-in-bio clicks."

user_payload = {
    "analysis": content_analyzer_output,
    "trending": trend_research_output,
    "brief": optional_creator_brief,
}
```

### 6.4 Error handling matrix

| Failure | Detection | Recovery |
|---|---|---|
| Drive 401 | `HttpError.status == 401` | Refresh token via `setup_google_oauth.py`; alert via WhatsApp. |
| Drive rate limit (403 userRateLimitExceeded) | error reason field | Exponential backoff 1→2→4→8 min, max 4 tries. |
| Claude 429 | SDK `RateLimitError` | Backoff + jitter; if 3 tries fail, mark draft `PENDING_AI`, retry next cycle. |
| Claude 529 (overloaded) | response status | Same as 429. |
| IG 4xx on container create | response.json.error.code | Surface to WhatsApp ("Caption violates IG rules: <msg>") and pause draft. |
| IG token expired | code 190 | Auto-refresh long-lived token; if refresh fails, WhatsApp the creator with re-auth link. |
| Twilio 21610 (recipient opted out) | `code` field | Halt approvals, log critical, require manual fix. |
| Network timeout | requests.Timeout | Retry up to 3× with 5 s sleep. |
| File too large (> 100 MB video) | local ffprobe pre-check | Transcode to 1080p H.264 ≤ 100 MB before upload. |

Full code shipped in `src/` — every public function has type hints + docstring describing the contract, side effects, and failure modes.

---

## 7. API Integration Details

### 7.1 Google Drive

- **Endpoint:** `https://www.googleapis.com/drive/v3/files`
- **Auth:** OAuth 2.0 (Desktop client) → refresh token in `secrets/token.json`
- **Scope:** `https://www.googleapis.com/auth/drive.readonly`
- **Rate limit:** 20,000 queries / 100 s / user (effectively unlimited for polling).
- **Cost:** Free.
- **Listing query:** `q="'<FOLDER_ID>' in parents and trashed=false"` ordered by `modifiedTime desc`.

### 7.2 Instagram Graph API

- **Base:** `https://graph.facebook.com/v21.0`
- **Auth:** Long-lived user access token (60 days), auto-refreshed at T-7 days.
- **Endpoints used:**
  - `GET /{ig-user-id}?fields=biography,username,followers_count,profile_picture_url`
  - `GET /{ig-user-id}/insights?metric=impressions,reach,profile_views&period=day`
  - `POST /{ig-user-id}/media` — create container `{image_url|video_url, caption}`
  - `POST /{ig-user-id}/media_publish` — `{creation_id}`
  - `GET /{ig-media-id}/insights?metric=impressions,reach,likes,saved`
- **Rate limit:** 200 calls / hour / user. We use ≤ 10 / post.
- **Posting limit:** 50 API posts per IG account per 24h. We cap at `limits.max_posts_per_day` (default 3).
- **Cost:** Free.
- **Media constraints:** image ≤ 8 MB, JPEG; video ≤ 100 MB, MP4, ≤ 60 s for feed.

### 7.3 Anthropic Claude

- **Base:** `https://api.anthropic.com/v1/messages`
- **Auth:** `x-api-key` header.
- **Models:** `claude-sonnet-4-6` (vision + text). `claude-haiku-4-5-20251001` available for cheap fallbacks.
- **Rate limit:** tier-dependent; tier 1 = 50 req/min. Set `max_concurrency=2` in `src/content_analyzer.py`.
- **Pricing:** Sonnet 4.6 — $3 / MTok input, $15 / MTok output. Vision = ~1.6 tokens per image px (cached for repeated calls in same session via prompt caching).
- **Prompt caching:** enabled on system prompt + niche context. Reduces input cost by 90% on warm cache (5-min TTL).

### 7.4 Twilio WhatsApp

- **Base:** `https://api.twilio.com/2010-04-01`
- **Auth:** Basic auth with Account SID + Auth Token.
- **Sandbox vs Production:**
  - Sandbox: free, recipient must `join <code>` once. OK for v1.
  - Production: requires a WhatsApp Business sender + Meta-approved templates (~24-48h review).
- **Outbound (template required if > 24h since last user reply):**
  - `POST /Accounts/{sid}/Messages.json` with `From`, `To`, `ContentSid`, `ContentVariables`
- **Inbound webhook:** POST form-encoded payload to `WEBHOOK_PUBLIC_URL/webhook/twilio`.
- **Rate limit:** 1 msg/sec per number (sandbox), 80 msg/sec (prod).
- **Cost:** ~$0.005 / message (India). Trial gives $15.

### 7.5 (Optional) Apify — Instagram hashtag scraper

- **Actor:** `apify/instagram-hashtag-scraper`
- **Cost:** ~$0.30 per 1000 posts. We pull 50/day per niche → $0.015/day.

### 7.6 (Optional) SerpAPI

- **Endpoint:** `https://serpapi.com/search?engine=google_trends&q=<niche>+instagram`
- **Cost:** Free 100/month, then $50/month.

---

## 8. Complete Workflow Diagrams

### 8.1 Happy-path sequence (single post)

```
T+0:00   Creator drops "saree-red.jpg" + "brief.txt" in Drive
T+0:05   drive_watcher polls → NEW_FILE event
T+0:06   content_analyzer (Claude vision) ─ 4 s
T+0:08   trend_research ─ 6 s
T+0:14   caption_generator (Claude text) ─ 5 s
T+0:19   time_optimizer + profile_optimizer ─ 1 s
T+0:20   orchestrator writes draft + schedules at chosen slot
T+0:20   whatsapp_approval sends preview to creator
T+0:25   Creator replies "1" (approve)
T+0:25   orchestrator marks APPROVED, APScheduler job armed
T+X:00   At chosen slot → instagram_publisher
T+X:01     POST /media → creation_id
T+X:05     POST /media_publish → media_id  (IG processes async)
T+X:06   analytics_logger schedules 1h / 24h / 7d snapshots
T+1h     analytics_logger records first metrics row
```

### 8.2 Edit-loop

```
WhatsApp preview → creator replies: "2 make caption more punchy"
  → orchestrator stores edit_request, re-invokes caption_generator
    with feedback=text
  → new preview sent; loop until APPROVE or REJECT
```

### 8.3 Batch / catch-up

When the daemon starts after downtime it sees N new Drive files. It:

1. Caps daily posting volume at `limits.max_posts_per_day`.
2. Spaces scheduled times ≥ 3 hours apart to avoid spam-detection.
3. Sends one combined WhatsApp digest listing all drafts.

### 8.4 Timing budget per post

| Stage | Median | p95 |
|---|---|---|
| Drive poll → download | 5 s | 20 s |
| Vision analysis | 4 s | 12 s |
| Trend research | 6 s | 15 s |
| Caption generation | 5 s | 14 s |
| Time + profile + WhatsApp | 3 s | 8 s |
| **Total pre-approval** | **~25 s** | **~70 s** |
| Approval wait (human) | variable | — |
| Container create + publish | 5 s | 30 s |

---

## 9. Comprehensive Troubleshooting

### 9.1 Common issues

| Symptom | Cause | Fix |
|---|---|---|
| `RefreshError: invalid_grant` from Drive | token revoked or > 6 months idle | Delete `secrets/token.json`, re-run `setup_google_oauth.py`. |
| `(#10) Application does not have permission` from IG | Missing `instagram_content_publish` | Re-issue token with that scope from Graph Explorer. |
| `(#190) token expired` | 60d expired | Run `python scripts/setup_instagram.py --refresh`. We also schedule a daily check that auto-refreshes at T-7d. |
| `21408 Permission to send to this number denied` (Twilio) | Recipient didn't `join` sandbox | Resend join code instructions to creator. |
| Caption posts but hashtags missing | IG silently strips banned tags | Check `data/state.db.banned_tags`; the agent maintains a blocklist and refuses known-bad tags. |
| WhatsApp preview never arrives | Webhook URL wrong or ngrok died | Restart ngrok, update Twilio sandbox URL. |
| `anthropic.RateLimitError` | Spike in traffic | Lower `max_concurrency` in `config.yaml`; retry is automatic. |
| Posts publish but no insights | IG Insights has a 24h warm-up | Wait. Verify after 24h. |
| "Media URL must be HTTPS" from Graph API | Local file path passed | The publisher uploads to a temp HTTPS host (we use Drive's `webContentLink` after making the file public-link readable). |

### 9.2 Debug mode

```powershell
$env:LOG_LEVEL = "DEBUG"
python main.py --once --dry-run
```

- `--dry-run` skips the actual IG publish (logs payload only).
- `LOG_LEVEL=DEBUG` writes per-API-call dumps (with secrets redacted) to `logs/debug.log`.
- Adding `--no-whatsapp` auto-approves drafts (testing only).

### 9.3 Diagnostic commands

```powershell
python scripts/run_once.py --file <DriveFileId>     # process one specific file
python scripts/test_whatsapp.py                     # round-trip Twilio
python -c "from src.config import settings; print(settings.model_dump_json(indent=2))"
```

### 9.4 Reading the state DB

```powershell
python -m sqlite3 data/state.db
.tables
SELECT id, status, scheduled_at, instagram_media_id FROM posts ORDER BY id DESC LIMIT 10;
```

---

## 10. Security & Best Practices

### 10.1 Credential rules

- **Never** hardcode tokens in source. Always read from `os.environ` via `src/config.py`.
- `.env` and `secrets/` are in `.gitignore` from day one.
- Rotate Twilio Auth Token, Anthropic API key, and Meta App Secret on a fixed schedule (every 90 days) **and immediately** if a key ever appears in a chat, screenshot, or pastebin.
- IG long-lived tokens are auto-refreshed at T-7d. If a refresh fails, the creator is paged via WhatsApp with a re-auth link.
- Logs are redacted: any string starting with `sk-`, `EAA`, `AC`, or matching JWT regex is replaced with `***` before write.

### 10.2 Rate-limit monitoring

`src/state.py` maintains a `rate_limits` table:

| api | window_start | calls_in_window | limit |
|---|---|---|---|

A pre-call check in each client refuses to fire if `calls_in_window >= 0.9 * limit`. Breaches trigger a WhatsApp warning.

### 10.3 Production deployment

- Move from Twilio sandbox to a verified WhatsApp Business sender. Submit two templates: `post_preview` and `post_published`.
- Move `WEBHOOK_PUBLIC_URL` from ngrok to a real domain (Cloudflare Tunnel or a $5/mo VPS with Caddy + Let's Encrypt).
- Run as a non-root systemd user (`igauto`). Mount `data/` and `secrets/` from a separate, encrypted volume.
- Back up `data/state.db` daily (it's the source of truth for cost and scheduling history).
- Enable Meta Business Suite **2FA** on the Facebook account that owns the IG-linked Page.
- Monitor with `journalctl -u igauto -f` and a simple Healthchecks.io ping from the main loop.

### 10.4 Instagram ToS hygiene

- We use the **official Graph API** — no scraping of the IG site, no automated likes/follows/comments.
- Posting cadence capped at 3/day to stay well below the platform's 50/day API limit and out of spam-detection territory.
- Hashtag set is rotated and deduplicated across recent posts; identical 30-tag blocks across multiple posts are a known shadow-ban signal and are prevented at the caption-generator level.

---

## Quickstart cheat sheet

```powershell
git clone <repo>
cd "instagram automation"
py -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env       # fill in secrets
python scripts/setup_google_oauth.py
python scripts/setup_instagram.py --short-token "<paste>"
python scripts/test_whatsapp.py
python main.py --once        # first end-to-end run
python main.py --daemon      # continuous mode
```

---

## License & Disclaimer

This project automates posting to Instagram via Meta's **official** Graph API only. Use of unofficial reverse-engineered libraries (`instagrapi` etc.) is not supported and is at the user's own risk of account suspension. The author is not responsible for ToS violations resulting from misuse.
