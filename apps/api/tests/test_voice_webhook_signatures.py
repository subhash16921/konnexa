"""Voice TwiML/status webhooks must enforce Twilio signature validation.

These four endpoints are unauthenticated by design (Twilio calls them) — the
X-Twilio-Signature HMAC is their only authentication. Story ID-28 hardening.
"""

from __future__ import annotations

import pytest

from app.core.config import settings

VOICE_WEBHOOK_PATHS = [
    "/v1/voice/twiml",
    "/v1/voice/calls/status",
    "/v1/voice/twiml/inbound",
    "/v1/voice/twiml/inbound/complete",
]


@pytest.mark.parametrize("path", VOICE_WEBHOOK_PATHS)
def test_unsigned_post_rejected_when_validation_enabled(client, monkeypatch, path):
    monkeypatch.setattr(settings, "twilio_validate_webhooks", True)
    monkeypatch.setattr(settings, "twilio_auth_token", "test-auth-token")
    resp = client.post(path, data={"CallSid": "CA00000000000000000000000000000000"})
    assert resp.status_code == 403


@pytest.mark.parametrize("path", VOICE_WEBHOOK_PATHS)
def test_bad_signature_rejected_when_validation_enabled(client, monkeypatch, path):
    monkeypatch.setattr(settings, "twilio_validate_webhooks", True)
    monkeypatch.setattr(settings, "twilio_auth_token", "test-auth-token")
    resp = client.post(
        path,
        data={"CallSid": "CA00000000000000000000000000000000"},
        headers={"X-Twilio-Signature": "forged-signature"},
    )
    assert resp.status_code == 403


def test_twiml_serves_when_validation_disabled(client):
    # Local/test default: validation off — endpoint answers with TwiML.
    resp = client.post("/v1/voice/twiml", data={})
    assert resp.status_code == 200
    assert "<Response" in resp.text
