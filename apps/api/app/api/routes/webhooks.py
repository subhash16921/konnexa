from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel
from app.models.messaging import ChannelAccount, Conversation, Message
from app.models.ops import WebhookEvent
from app.schemas.webhooks import WebhookAccepted
from app.services import twilio as twilio_svc

log = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

TWILIO_PROVIDER = "twilio"


def _store_webhook(
    db,
    *,
    provider_event_id: str,
    event_type: str,
    raw: dict,
    organization_id=None,
) -> WebhookEvent | None:
    """Persist raw Twilio payload. Returns None if duplicate (idempotency)."""
    event = WebhookEvent(
        organization_id=organization_id,
        provider=TWILIO_PROVIDER,
        provider_event_id=provider_event_id,
        event_type=event_type,
        received_at=datetime.now(UTC),
        raw_payload=raw,
    )
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        log.info("Duplicate webhook %s — skipped", provider_event_id)
        return None
    return event


def _lookup_channel_account(db, to_number: str) -> ChannelAccount | None:
    """Find the channel account whose provisioned number matches `to_number`."""
    return db.scalars(
        select(ChannelAccount).where(
            ChannelAccount.provider_account_id == to_number,
            ChannelAccount.status == "active",
        )
    ).first()


def _find_or_create_contact(
    db, *, organization_id, channel_type: str, channel_value: str
) -> Contact:
    """Return existing contact for this channel identity, or create a new one."""
    channel = db.scalars(
        select(ContactChannel).where(
            ContactChannel.organization_id == organization_id,
            ContactChannel.channel_type == channel_type,
            ContactChannel.channel_value == channel_value,
        )
    ).first()

    if channel:
        return db.get(Contact, channel.contact_id)

    contact = Contact(
        organization_id=organization_id,
        display_name=channel_value,
        lifecycle_stage="lead",
        consent_status="unknown",
    )
    db.add(contact)
    db.flush()

    db.add(
        ContactChannel(
            organization_id=organization_id,
            contact_id=contact.id,
            channel_type=channel_type,
            channel_value=channel_value,
            is_primary=True,
        )
    )
    db.flush()
    return contact


def _find_or_open_conversation(
    db, *, organization_id, contact_id, channel_account_id, channel_type: str
) -> Conversation:
    """Return the open conversation for this contact+channel, or create one."""
    conv = db.scalars(
        select(Conversation).where(
            Conversation.organization_id == organization_id,
            Conversation.contact_id == contact_id,
            Conversation.channel_type == channel_type,
            Conversation.status == "open",
        )
    ).first()

    if conv:
        return conv

    conv = Conversation(
        organization_id=organization_id,
        contact_id=contact_id,
        channel_account_id=channel_account_id,
        channel_type=channel_type,
        status="open",
        priority="normal",
    )
    db.add(conv)
    db.flush()
    return conv


def _validate_signature(request: Request, form: dict) -> bool:
    if not settings.twilio_validate_webhooks:
        return True
    signature = request.headers.get("X-Twilio-Signature", "")
    url = str(request.url)
    return twilio_svc.validate_webhook_signature(url, form, signature)


# ---------------------------------------------------------------------------
# Twilio — inbound SMS and WhatsApp
# ---------------------------------------------------------------------------

@router.post("/twilio", status_code=204)
async def twilio_messaging(request: Request) -> Response:
    """
    Receives inbound SMS and WhatsApp messages from Twilio.
    Twilio sends application/x-www-form-urlencoded.
    Returns 204 (no TwiML needed for messaging webhooks).
    """
    form = dict(await request.form())

    if not _validate_signature(request, form):
        log.warning("Invalid Twilio signature on messaging webhook")
        return Response(status_code=403)

    message_sid: str = form.get("MessageSid") or str(uuid4())
    raw_from: str = form.get("From", "")
    raw_to: str = form.get("To", "")
    body: str = form.get("Body", "")

    is_whatsapp = raw_from.startswith("whatsapp:")
    channel_type = "whatsapp" if is_whatsapp else "sms"
    from_number = raw_from.replace("whatsapp:", "")
    to_number = raw_to.replace("whatsapp:", "")

    with SessionLocal() as db:
        account = _lookup_channel_account(db, to_number)
        if not account:
            log.warning(
                "No channel account for number %s — webhook ignored", to_number)
            return Response(status_code=204)

        org_id = account.organization_id

        event = _store_webhook(
            db,
            provider_event_id=message_sid,
            event_type=f"{channel_type}.inbound",
            raw=form,
            organization_id=org_id,
        )
        if event is None:
            return Response(status_code=204)

        contact = _find_or_create_contact(
            db, organization_id=org_id, channel_type=channel_type, channel_value=from_number
        )
        conv = _find_or_open_conversation(
            db,
            organization_id=org_id,
            contact_id=contact.id,
            channel_account_id=account.id,
            channel_type=channel_type,
        )

        db.add(
            Message(
                organization_id=org_id,
                conversation_id=conv.id,
                contact_id=contact.id,
                direction="inbound",
                channel_type=channel_type,
                message_type="text",
                body=body,
                provider_message_id=message_sid,
                status="received",
                sent_at=datetime.now(UTC),
            )
        )
        conv.last_message_at = datetime.now(UTC)
        db.commit()

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Twilio — inbound voice call
# ---------------------------------------------------------------------------

_INBOUND_CALL_TWIML = """\
<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="Polly.Joanna">
    Thank you for calling. Please hold while we connect you to an agent.
  </Say>
  <Pause length="30"/>
  <Say voice="Polly.Joanna">
    We were unable to connect your call. Please try again later. Goodbye.
  </Say>
  <Hangup/>
</Response>"""


@router.post("/twilio/voice", response_class=PlainTextResponse)
async def twilio_voice(request: Request) -> PlainTextResponse:
    """
    Receives inbound voice calls from Twilio.
    Returns TwiML XML to instruct Twilio how to handle the call.
    """
    form = dict(await request.form())

    if not _validate_signature(request, form):
        log.warning("Invalid Twilio signature on voice webhook")
        return PlainTextResponse("<Response><Hangup/></Response>", status_code=403)

    call_sid: str = form.get("CallSid") or str(uuid4())
    from_number: str = form.get("From", "")
    to_number: str = form.get("To", "")
    call_status: str = form.get("CallStatus", "ringing")

    with SessionLocal() as db:
        account = _lookup_channel_account(db, to_number)
        org_id = account.organization_id if account else None

        event = _store_webhook(
            db,
            provider_event_id=call_sid,
            event_type="voice.inbound",
            raw=form,
            organization_id=org_id,
        )
        if event is None:
            return PlainTextResponse(_INBOUND_CALL_TWIML, media_type="text/xml")

        if org_id:
            contact = _find_or_create_contact(
                db, organization_id=org_id, channel_type="voice", channel_value=from_number
            )
            db.add(
                Call(
                    organization_id=org_id,
                    contact_id=contact.id,
                    channel_account_id=account.id if account else None,
                    direction="inbound",
                    call_type="pstn",
                    status=call_status,
                    from_number=from_number,
                    to_number=to_number,
                    twilio_call_sid=call_sid,
                    started_at=datetime.now(UTC),
                )
            )
            db.commit()

    return PlainTextResponse(_INBOUND_CALL_TWIML, media_type="text/xml")


# ---------------------------------------------------------------------------
# Twilio — status callbacks (call and message)
# ---------------------------------------------------------------------------

@router.post("/twilio/status", status_code=204)
async def twilio_status_callback(request: Request) -> Response:
    """
    Receives call-completed and message-status callbacks from Twilio.
    Updates the relevant call or message record.
    """
    form = dict(await request.form())

    call_sid: str | None = form.get("CallSid")
    call_status: str | None = form.get("CallStatus")
    message_sid: str | None = form.get("MessageSid")
    message_status: str | None = form.get("MessageStatus")

    with SessionLocal() as db:
        if call_sid and call_status:
            call = db.scalars(
                select(Call).where(Call.twilio_call_sid == call_sid)
            ).first()
            if call:
                call.status = call_status
                duration_raw = form.get("CallDuration")
                if duration_raw:
                    call.duration_seconds = int(duration_raw)
                if call_status in ("completed", "failed", "busy", "no-answer", "canceled"):
                    call.ended_at = datetime.now(UTC)
                db.commit()

        elif message_sid and message_status:
            msg = db.scalars(
                select(Message).where(
                    Message.provider_message_id == message_sid)
            ).first()
            if msg:
                msg.status = message_status
                db.commit()

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Generic webhook fallback (non-Twilio providers)
# ---------------------------------------------------------------------------

@router.post("/{provider}", response_model=WebhookAccepted, status_code=202)
async def receive_webhook(provider: str, request: Request) -> WebhookAccepted:
    payload = await request.json()
    provider_event_id = str(
        payload.get("id") or payload.get(
            "event_id") or payload.get("message_id") or uuid4()
    )
    event_type = str(payload.get("type") or payload.get("event") or "unknown")

    with SessionLocal() as db:
        event = WebhookEvent(
            provider=provider,
            provider_event_id=provider_event_id,
            event_type=event_type,
            received_at=datetime.now(UTC),
            raw_payload=payload,
        )
        db.add(event)
        db.commit()
        db.refresh(event)
        return WebhookAccepted(id=str(event.id))
