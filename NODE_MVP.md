# Node MVP — Quick Start

Node version of the pipeline. Coexists with the Python code; nothing in `src/` or `scripts/` was touched.

## Layout

```
server.js
config/firebase.js
services/
  imageAnalyzer.js    # Claude vision -> caption/hashtags JSON
  whatsappService.js  # Twilio outbound
  instagramService.js # Instagram Graph publish (container -> publish)
  scheduler.js        # Polls Firestore for approved posts
routes/
  upload.js           # POST /api/upload (multipart: image)
  webhook.js          # POST /api/webhook/whatsapp (Twilio inbound)
```

## Install

```powershell
npm install
```

## Credentials needed (.env)

Copy `.env.example` to `.env` then fill:

| Var | How to get |
|---|---|
| `ANTHROPIC_API_KEY` | https://console.anthropic.com |
| `INSTAGRAM_USER_ID` + `INSTAGRAM_ACCESS_TOKEN` | run `python scripts/setup_instagram.py` (writes IG_USER_ID / IG_LONG_LIVED_TOKEN — the Node code reads both names) |
| `TWILIO_ACCOUNT_SID` + `TWILIO_AUTH_TOKEN` | https://console.twilio.com (rotate token — old one was exposed) |
| `TWILIO_WHATSAPP_NUMBER` | sandbox: `whatsapp:+14155238886` |
| `CREATOR_WHATSAPP_NUMBER` | your number `whatsapp:+91XXXXXXXXXX` (must opt-in to Twilio sandbox first) |
| Firebase service-account JSON | Firebase console -> Project settings -> Service accounts -> Generate new private key -> save to `config/firebase-key.json` |
| `CLOUDINARY_CLOUD_NAME` / `CLOUDINARY_API_KEY` / `CLOUDINARY_API_SECRET` | https://cloudinary.com/console (free tier, no card) — used for image hosting in place of Firebase Storage |

## Run

```powershell
npm start
# server on :3000, scheduler tick every 5 min
```

## Test flow

```powershell
# 1. health
curl http://localhost:3000/health

# 2. upload image -> Claude analysis -> Firestore -> WhatsApp DM with preview
curl -X POST http://localhost:3000/api/upload -F "image=@test.jpg"

# 3. reply on WhatsApp: yes | no | edit <caption> | time <new time>
# 4. scheduler picks up status=approved every 5 min and publishes
```

## Twilio webhook URL

Twilio sandbox needs a public URL for inbound replies. Use ngrok:

```powershell
ngrok http 3000
# point Twilio sandbox "WHEN A MESSAGE COMES IN" -> https://<id>.ngrok.io/api/webhook/whatsapp
```

## Firestore schema

Collection `posts`:

```
{
  fileName, storagePath, imageUrl,
  analysis: { caption, hashtags, best_time, content_type, description },
  status: pending_approval | approved | publishing | published | rejected | publish_failed,
  createdAt, approvedAt?, publishedAt?,
  approvalSent, approvalMessageSid?,
  instagramMediaId?, lastError?
}
```

## Known gaps (intentional, MVP scope)

- Scheduler publishes immediately when `status == approved`; ignores `best_time`. Hook real scheduling later (node-schedule).
- No image preview attached to WhatsApp message yet (Twilio sandbox supports `MediaUrl` — passed when `imageUrl` is set, but signed URL has 7-day expiry).
- No retry on Instagram publish failure beyond status flag.
- Webhook always operates on the latest pending post; multi-post backlog not modeled.

## Coexistence with Python pipeline

The Python orchestrator in `main.py` / `src/` polls Google Drive. The Node MVP starts from a manual upload endpoint. Both write/read the same `posts` Firestore collection if you point them at the same project.
