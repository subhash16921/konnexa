from __future__ import annotations

from fastapi import Request

from app.core.config import settings
from app.services import twilio as twilio_svc


def validate_twilio_signature(request: Request, form: dict) -> bool:
    """True when the request carries a valid X-Twilio-Signature (or validation is off).

    Shared by every Twilio-facing webhook route — messaging, recording AND the
    voice TwiML/status endpoints all accept unauthenticated POSTs otherwise.
    """
    if not settings.twilio_validate_webhooks:
        return True
    signature = request.headers.get("X-Twilio-Signature", "")
    # Container Apps terminates TLS; request.url shows the internal http:// scheme,
    # which would break the HMAC check. Reconstruct the public URL from api_base_url.
    base = settings.api_base_url.rstrip("/")
    path = str(request.url.path)
    url = base + path + (f"?{request.url.query}" if request.url.query else "")
    # AccountSid in the payload tells us whether this is a subaccount webhook;
    # pass it so validation uses the correct per-subaccount auth token from Key Vault.
    account_sid = form.get("AccountSid") or None
    return twilio_svc.validate_webhook_signature(url, form, signature, account_sid=account_sid)
