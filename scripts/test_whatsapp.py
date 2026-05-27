"""Sends a single test WhatsApp message to the creator."""

from twilio.rest import Client

from src.config import settings


def main() -> None:
    client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
    msg = client.messages.create(
        from_=settings.twilio_whatsapp_from,
        to=settings.creator_whatsapp_to,
        body="✅ Instagram automation — WhatsApp wiring works.",
    )
    print(f"SID: {msg.sid}")


if __name__ == "__main__":
    main()
