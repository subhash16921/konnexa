from __future__ import annotations

from dataclasses import dataclass

from twilio.rest import Client

from app.core.config import settings


def master_client() -> Client:
    """Client authenticated as the master account (used for provisioning)."""
    if not settings.twilio_account_sid or not settings.twilio_auth_token:
        raise RuntimeError("Twilio credentials are not configured.")
    return Client(settings.twilio_account_sid, settings.twilio_auth_token)


# Backwards-compatible alias for existing call sites that use the master account.
_client = master_client


def client_for_org(subaccount_sid: str) -> Client:
    """Client authenticated as an org's Twilio subaccount.

    Fetches the subaccount auth token from Key Vault. A subaccount authenticates
    with its own SID + token, so no master credentials are involved here.
    """
    from app.core import keyvault
    from app.services.twilio_provisioning import subaccount_secret_name

    token = keyvault.get_secret(subaccount_secret_name(subaccount_sid))
    if not token:
        raise RuntimeError(f"No auth token in Key Vault for Twilio subaccount {subaccount_sid}.")
    return Client(subaccount_sid, token)


@dataclass(frozen=True)
class SentMessage:
    provider_message_id: str
    status: str


@dataclass(frozen=True)
class InitiatedCall:
    twilio_call_sid: str
    status: str


def _message_status_callback_url() -> str:
    """Delivery-receipt webhook so Message.status tracks Twilio's lifecycle
    (queued → sent → delivered / undelivered / failed)."""
    return f"{settings.api_base_url}/v1/webhooks/twilio/status"


def send_sms(*, from_number: str, to_number: str, body: str) -> SentMessage:
    """Send an outbound SMS. Returns the Twilio message SID and initial status."""
    client = _client()
    msg = client.messages.create(
        from_=from_number,
        to=to_number,
        body=body,
        status_callback=_message_status_callback_url(),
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
        status_callback=_message_status_callback_url(),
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
        kwargs["status_callback_event"] = ["initiated", "ringing", "answered", "completed"]
        kwargs["status_callback_method"] = "POST"
    call = client.calls.create(**kwargs)
    return InitiatedCall(twilio_call_sid=call.sid, status=call.status)


def initiate_dialler_call(
    *,
    from_number: str,
    to_number: str,
    twiml_url: str,
    status_callback_url: str,
    amd_enabled: bool = False,
    amd_callback_url: str | None = None,
    twilio_subaccount_sid: str | None = None,
) -> InitiatedCall:
    """Initiate an outbound power-dialler call with optional AMD.

    Uses subaccount credentials when twilio_subaccount_sid is provided
    (future: fetch subaccount auth_token from Key Vault; for now, uses
    the master account auth_token to authenticate as the subaccount).
    """
    if twilio_subaccount_sid:
        client = Client(
            settings.twilio_account_sid,
            settings.twilio_auth_token,
            twilio_subaccount_sid,
        )
    else:
        client = _client()

    kwargs: dict = dict(
        from_=from_number,
        to=to_number,
        url=twiml_url,
        status_callback=status_callback_url,
        status_callback_event=["initiated", "ringing", "answered", "completed"],
        status_callback_method="POST",
    )

    if amd_enabled and amd_callback_url:
        kwargs["machine_detection"] = "DetectMessageEnd"
        kwargs["async_amd"] = True
        kwargs["async_amd_status_callback"] = amd_callback_url

    call = client.calls.create(**kwargs)
    return InitiatedCall(twilio_call_sid=call.sid, status=call.status)


def get_call_status(call_sid: str) -> str:
    """Fetch the current status of a call from Twilio."""
    client = _client()
    call = client.calls(call_sid).fetch()
    return call.status


def get_conference_sid_by_name(
    conference_name: str,
    twilio_subaccount_sid: str | None = None,
) -> str | None:
    """Look up an active conference SID by its friendly name."""
    if twilio_subaccount_sid:
        client = Client(
            settings.twilio_account_sid, settings.twilio_auth_token, twilio_subaccount_sid
        )
    else:
        client = _client()
    conferences = client.conferences.list(
        friendly_name=conference_name, status="in-progress", limit=1
    )
    return conferences[0].sid if conferences else None


def get_agent_participant_call_sid(
    conference_sid: str,
    contact_call_sid: str,
    twilio_subaccount_sid: str | None = None,
) -> str | None:
    """
    Return the agent's participant call SID in the conference.
    Identifies the agent as the participant whose call SID is NOT the contact's.
    """
    if twilio_subaccount_sid:
        client = Client(
            settings.twilio_account_sid, settings.twilio_auth_token, twilio_subaccount_sid
        )
    else:
        client = _client()
    participants = client.conferences(conference_sid).participants.list()
    for p in participants:
        if p.call_sid != contact_call_sid:
            return p.call_sid
    return None


@dataclass(frozen=True)
class ConferenceParticipant:
    call_sid: str  # participant's call SID (used to update/remove)


def add_conference_monitor(
    *,
    conference_sid: str,
    from_number: str,
    supervisor_identity: str,  # Twilio Client identity (user UUID as string)
    mode: str,  # "listen" | "whisper" | "barge"
    agent_call_sid: str | None = None,
    twilio_subaccount_sid: str | None = None,
) -> ConferenceParticipant:
    """
    Dial the supervisor's browser into the conference.

    listen:  muted=True
    whisper: coaching=True, call_sid_to_coach=agent_call_sid
    barge:   muted=False (everyone hears everyone)
    """
    if twilio_subaccount_sid:
        client = Client(
            settings.twilio_account_sid, settings.twilio_auth_token, twilio_subaccount_sid
        )
    else:
        client = _client()

    kwargs: dict = dict(
        from_=from_number,
        to=f"client:{supervisor_identity}",
        early_media=True,
    )

    if mode == "listen":
        kwargs["muted"] = True
    elif mode == "whisper":
        if not agent_call_sid:
            raise ValueError("agent_call_sid is required for whisper mode")
        kwargs["coaching"] = True
        kwargs["call_sid_to_coach"] = agent_call_sid
    elif mode == "barge":
        kwargs["muted"] = False
    else:
        raise ValueError(f"Unknown monitor mode: {mode!r}")

    participant = client.conferences(conference_sid).participants.create(**kwargs)
    return ConferenceParticipant(call_sid=participant.call_sid)


def update_conference_monitor(
    *,
    conference_sid: str,
    supervisor_call_sid: str,
    mode: str,
    agent_call_sid: str | None = None,
    twilio_subaccount_sid: str | None = None,
) -> None:
    """Change the supervisor's monitoring mode mid-call."""
    if twilio_subaccount_sid:
        client = Client(
            settings.twilio_account_sid, settings.twilio_auth_token, twilio_subaccount_sid
        )
    else:
        client = _client()

    kwargs: dict = {}
    if mode == "listen":
        kwargs["muted"] = True
        kwargs["coaching"] = False
    elif mode == "whisper":
        if not agent_call_sid:
            raise ValueError("agent_call_sid is required for whisper mode")
        kwargs["muted"] = False
        kwargs["coaching"] = True
        kwargs["call_sid_to_coach"] = agent_call_sid
    elif mode == "barge":
        kwargs["muted"] = False
        kwargs["coaching"] = False
    else:
        raise ValueError(f"Unknown monitor mode: {mode!r}")

    client.conferences(conference_sid).participants(supervisor_call_sid).update(**kwargs)


def remove_conference_monitor(
    *,
    conference_sid: str,
    supervisor_call_sid: str,
    twilio_subaccount_sid: str | None = None,
) -> None:
    """Remove the supervisor participant from the conference."""
    if twilio_subaccount_sid:
        client = Client(
            settings.twilio_account_sid, settings.twilio_auth_token, twilio_subaccount_sid
        )
    else:
        client = _client()
    client.conferences(conference_sid).participants(supervisor_call_sid).delete()


def validate_webhook_signature(
    url: str,
    post_params: dict[str, str],
    signature: str,
    account_sid: str | None = None,
) -> bool:
    """Validate that an incoming webhook request genuinely came from Twilio.

    Twilio signs requests with the auth token of the account that owns the
    phone number. For subaccount numbers, that is the subaccount's own token
    (not the master token). Pass account_sid from the webhook payload's
    AccountSid field so the correct token is fetched from Key Vault.
    """
    from twilio.request_validator import RequestValidator

    if account_sid and account_sid != settings.twilio_account_sid:
        # Subaccount webhook — fetch the subaccount's auth token from Key Vault.
        from app.core import keyvault
        from app.services.twilio_provisioning import subaccount_secret_name

        auth_token = keyvault.get_secret(subaccount_secret_name(account_sid))
        if not auth_token:
            raise RuntimeError(f"No auth token in Key Vault for Twilio subaccount {account_sid}.")
    else:
        if not settings.twilio_auth_token:
            raise RuntimeError("Twilio auth token is not configured.")
        auth_token = settings.twilio_auth_token

    validator = RequestValidator(auth_token)
    return validator.validate(url, post_params, signature)
