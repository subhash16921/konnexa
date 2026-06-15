from __future__ import annotations

from dataclasses import dataclass

from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client

from app.core.config import settings


def _client() -> Client:
    if not settings.twilio_account_sid or not settings.twilio_auth_token:
        raise RuntimeError("Twilio credentials are not configured.")
    return Client(settings.twilio_account_sid, settings.twilio_auth_token)


@dataclass(frozen=True)
class SentMessage:
    provider_message_id: str
    status: str


@dataclass(frozen=True)
class InitiatedCall:
    twilio_call_sid: str
    status: str


def send_sms(*, from_number: str, to_number: str, body: str) -> SentMessage:
    """Send an outbound SMS. Returns the Twilio message SID and initial status."""
    client = _client()
    msg = client.messages.create(
        from_=from_number,
        to=to_number,
        body=body,
    )
    return SentMessage(provider_message_id=msg.sid, status=msg.status)


def send_whatsapp(*, from_number: str, to_number: str, body: str) -> SentMessage:
    """Send an outbound WhatsApp message via Twilio.

    from_number and to_number should be E.164 digits only (e.g. +14155238886).
    The whatsapp: prefix is added here.
    """
    client = _client()
    msg = client.messages.create(
        from_=f"whatsapp:{from_number}",
        to=f"whatsapp:{to_number}",
        body=body,
    )
    return SentMessage(provider_message_id=msg.sid, status=msg.status)


def initiate_call(
    *,
    from_number: str,
    to_number: str,
    twiml_url: str,
    status_callback_url: str | None = None,
) -> InitiatedCall:
    """Initiate an outbound PSTN call.

    twiml_url: publicly reachable URL that Twilio will fetch TwiML from when
               the call connects (e.g. your /v1/webhooks/twilio/voice/twiml endpoint).
    """
    client = _client()
    kwargs: dict = dict(from_=from_number, to=to_number, url=twiml_url)
    if status_callback_url:
        kwargs["status_callback"] = status_callback_url
        kwargs["status_callback_event"] = [
            "initiated", "ringing", "answered", "completed"]
        kwargs["status_callback_method"] = "POST"
    call = client.calls.create(**kwargs)
    return InitiatedCall(twilio_call_sid=call.sid, status=call.status)


def get_call_status(call_sid: str) -> str:
    """Fetch the current status of a call from Twilio."""
    client = _client()
    call = client.calls(call_sid).fetch()
    return call.status


def validate_webhook_signature(
    url: str,
    post_params: dict[str, str],
    signature: str,
) -> bool:
    """Validate that an incoming webhook request genuinely came from Twilio."""
    from twilio.request_validator import RequestValidator

    if not settings.twilio_auth_token:
        raise RuntimeError("Twilio auth token is not configured.")
    validator = RequestValidator(settings.twilio_auth_token)
    return validator.validate(url, post_params, signature)
