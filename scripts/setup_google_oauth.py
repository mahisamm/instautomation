"""
First-time Google OAuth flow.

Reads secrets/credentials.json (downloaded from Google Cloud Console),
prompts you to approve in a browser, writes secrets/token.json.

Re-run this only if the refresh token becomes invalid.
"""

from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

from src.config import settings

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


def main() -> None:
    cred = Path(settings.google_credentials_path)
    tok = Path(settings.google_token_path)
    if not cred.exists():
        raise SystemExit(f"Place your OAuth client JSON at {cred} first (see README Phase 2).")

    flow = InstalledAppFlow.from_client_secrets_file(str(cred), SCOPES)
    creds = flow.run_local_server(port=0)
    tok.parent.mkdir(parents=True, exist_ok=True)
    tok.write_text(creds.to_json(), encoding="utf-8")
    print(f"OK — wrote {tok}")


if __name__ == "__main__":
    main()
