from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from twilio.twiml.voice_response import Dial, VoiceResponse

from app.api.webhook_security import validate_twilio_signature
from app.core.config import settings
from app.core.redis import get_redis
from app.db.session import SessionLocal, set_org_context, system_db_session
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel
from app.models.dialler import CampaignCall, CampaignSession
from app.models.identity import Organization
from app.models.messaging import ChannelAccount, Conversation, Message
from app.models.ops import WebhookEvent
from app.models.templates import Campaign, CampaignRecipient
from app.schemas.webhooks import WebhookAccepted
from app.services import auto_reply, webhooks_out
from app.services.call_routing import pick_inbound_agent
from app.services.dialler import (
    ACW_KEY,
    STATS_KEY,
    AgentStatus,
    _publish,
    agent_state_set,
    dial_next,
)
from app.services.entitlements import SERVICE_AI_ASSIST, check_entitlement
from app.workers.service_bus import enqueue_workflow

log = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

TWILIO_PROVIDER = "twilio"

# Twilio CTWA referral params → metadata keys (Story 3.4). Allowlisted: these
# values are attacker-influenced (ad creative / unsigned DEV posts) and render
# in the contact UI, so unknown keys are dropped rather than persisted.
_CTWA_REFERRAL_PARAMS = {
    "ReferralSourceId": "sourceid",
    "ReferralSourceType": "sourcetype",
    "ReferralSourceUrl": "sourceurl",
    "ReferralHeadline": "headline",
    "ReferralBody": "body",
    "ReferralCtwaClid": "ctwaclid",
    "ReferralMediaId": "mediaid",
    "ReferralMediaContentType": "mediacontenttype",
    "ReferralMediaUrl": "mediaurl",
}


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


# Shared with the voice TwiML routes — moved to app.api.webhook_security.
_validate_signature = validate_twilio_signature


# ---------------------------------------------------------------------------
# Twilio — inbound SMS and WhatsApp
# ---------------------------------------------------------------------------


@router.post("/twilio", status_code=204)
async def twilio_messaging(request: Request, background_tasks: BackgroundTasks) -> Response:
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
        # channel_accounts SELECT is unrestricted (migration 202606290003) so this
        # lookup works without org context — it resolves which org owns the number.
        account = _lookup_channel_account(db, to_number)
        if not account:
            log.warning("No channel account for number %s — webhook ignored", to_number)
            return Response(status_code=204)

        org_id = account.organization_id
        # Set RLS context before any write to tenant-scoped tables.
        set_org_context(db, org_id)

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

        # CTWA ad attribution (Story 3.4, FR-11, AD-7): a click-to-WhatsApp ad
        # lands as a normal inbound message carrying Referral* params. Only the
        # known param set is persisted, length-capped — these values render in
        # the contact UI and reach us unauthenticated when signature validation
        # is off (review finding). The raw form is already in webhook_events.
        # Strictly additive — no referral, no change.
        if is_whatsapp:
            referral = {
                key: str(form[param])[:512]
                for param, key in _CTWA_REFERRAL_PARAMS.items()
                if form.get(param)
            }
            if referral:
                if contact.source is None:
                    # First-touch attribution only — never overwrite
                    # webhook:/csv/manual, nor a deliberately blanked "".
                    contact.source = "ctwa"
                # First-touch for the payload too: a later ad click must not
                # silently rewrite which ad acquired this lead/thread.
                # Reassign (not mutate): in-place JSONB edits aren't tracked.
                if "ctwa" not in (contact.metadata_ or {}):
                    contact.metadata_ = {**(contact.metadata_ or {}), "ctwa": referral}
                if "ctwa" not in (conv.metadata_ or {}):
                    conv.metadata_ = {**(conv.metadata_ or {}), "ctwa": referral}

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
        background_tasks.add_task(
            webhooks_out.emit,
            org_id,
            "message.received",
            {
                "conversation_id": str(conv.id),
                "contact_id": str(contact.id),
                "channel_type": channel_type,
                "body": body,
            },
        )

        # After-hours auto-reply (ID-37): WhatsApp only, gated + deduped inside
        # the service, never raises — inbound ingestion must not depend on it.
        if is_whatsapp:
            org = db.get(Organization, org_id)
            if org is not None:
                auto_reply.maybe_send_after_hours_reply(
                    db, org=org, conversation=conv, account=account, to_number=from_number
                )

        db.commit()

    try:
        import json as _json

        get_redis().publish(f"org:{org_id}:conversations", _json.dumps({"type": "update"}))
    except Exception:  # noqa: BLE001
        pass

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Twilio — inbound voice call
# ---------------------------------------------------------------------------

CALLS_CH = "org:{}:calls"


def _publish_call_update(org_id, call: Call) -> None:
    """Push a call update to the org's Redis pub/sub channel. Best-effort."""
    try:
        payload = {
            "id": str(call.id),
            "direction": call.direction,
            "call_type": call.call_type,
            "status": call.status,
            "from_number": call.from_number,
            "to_number": call.to_number,
            "duration_seconds": call.duration_seconds,
            "started_at": call.started_at.isoformat() if call.started_at else None,
            "ended_at": call.ended_at.isoformat() if call.ended_at else None,
            "twilio_call_sid": call.twilio_call_sid,
            "disposition": call.disposition,
            "notes": None,
        }
        import json as _json

        get_redis().publish(CALLS_CH.format(org_id), _json.dumps(payload))
    except Exception:  # noqa: BLE001
        pass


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

    with SessionLocal() as db:
        # channel_accounts SELECT is unrestricted (migration 202606290003).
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
            response = VoiceResponse()
            response.say("We were unable to process your call. Please try again later.")
            response.hangup()
            return PlainTextResponse(str(response), media_type="text/xml")

        if org_id:
            # Set RLS context before writing to tenant-scoped tables.
            set_org_context(db, org_id)
            contact = _find_or_create_contact(
                db, organization_id=org_id, channel_type="voice", channel_value=from_number
            )
            # Pick the agent BEFORE creating the Call so the row carries
            # attribution — this powers agent-scoped call history, per-agent
            # reports, and sticky routing (shared with routes/voice.py).
            membership = pick_inbound_agent(
                db,
                org_id,
                from_number=from_number or None,
                caller_contact_id=contact.id,
                required_skill=(account.settings or {}).get("required_skill") if account else None,
            )
            call = Call(
                organization_id=org_id,
                contact_id=contact.id,
                channel_account_id=account.id if account else None,
                direction="inbound",
                call_type="pstn",
                status="ringing",
                from_number=from_number,
                to_number=to_number,
                agent_user_id=membership.user_id if membership else None,
                twilio_call_sid=call_sid,
                started_at=datetime.now(UTC),
            )
            db.add(call)
            db.commit()
            set_org_context(db, org_id)
            db.refresh(call)
            _publish_call_update(org_id, call)

            response = VoiceResponse()
            if membership:
                action_url = f"/v1/voice/twiml/inbound/complete?org_id={org_id}"
                dial = Dial(answer_on_bridge=True, action=action_url, method="POST")
                dial.client(str(membership.user_id))
                response.append(dial)
            else:
                response.say("All agents are currently unavailable. Please try again later.")
                response.hangup()
            return PlainTextResponse(str(response), media_type="text/xml")

    # No matching channel account — reject gracefully
    response = VoiceResponse()
    response.say("This number is not in service.")
    response.hangup()
    return PlainTextResponse(str(response), media_type="text/xml")


# ---------------------------------------------------------------------------
# Twilio — status callbacks (call and message)
# ---------------------------------------------------------------------------


@router.post("/twilio/status", status_code=204)
async def twilio_status_callback(request: Request, background_tasks: BackgroundTasks) -> Response:
    """
    Receives call-completed and message-status callbacks from Twilio.
    Updates the relevant call or message record.
    """
    form = dict(await request.form())

    call_sid: str | None = form.get("CallSid")
    call_status: str | None = form.get("CallStatus")
    message_sid: str | None = form.get("MessageSid")
    message_status: str | None = form.get("MessageStatus")

    def _resolve_org(db, to_num: str, from_num: str) -> None:
        """Set RLS context by looking up the org from either the To or From number.
        channel_accounts SELECT is unrestricted (migration 202606290003)."""
        acct = (
            db.scalars(
                select(ChannelAccount).where(
                    ChannelAccount.provider_account_id == to_num,
                    ChannelAccount.status == "active",
                )
            ).first()
            or db.scalars(
                select(ChannelAccount).where(
                    ChannelAccount.provider_account_id == from_num,
                    ChannelAccount.status == "active",
                )
            ).first()
        )
        if acct:
            set_org_context(db, acct.organization_id)

    with SessionLocal() as db:
        if call_sid and call_status:
            _resolve_org(db, form.get("To", ""), form.get("From", ""))
            call = db.scalars(select(Call).where(Call.twilio_call_sid == call_sid)).first()
            if call:
                call.status = call_status
                duration_raw = form.get("CallDuration")
                if duration_raw:
                    call.duration_seconds = int(duration_raw)
                if call_status in ("completed", "failed", "busy", "no-answer", "canceled"):
                    call.ended_at = datetime.now(UTC)
                if call_status == "completed":
                    background_tasks.add_task(
                        webhooks_out.emit,
                        call.organization_id,
                        "call.completed",
                        {
                            "id": str(call.id),
                            "direction": call.direction,
                            "duration_seconds": call.duration_seconds,
                            "from_number": call.from_number,
                            "to_number": call.to_number,
                        },
                    )
                db.commit()

        elif message_sid and message_status:
            # WhatsApp status callbacks prefix numbers with "whatsapp:", but
            # channel_accounts stores bare E.164 — strip before the org lookup.
            _resolve_org(
                db,
                form.get("To", "").replace("whatsapp:", ""),
                form.get("From", "").replace("whatsapp:", ""),
            )
            msg = db.scalars(
                select(Message).where(Message.provider_message_id == message_sid)
            ).first()
            if msg:
                msg.status = message_status
                # Campaign recipients track their message's delivery outcome —
                # the recipients table is what a campaign owner actually watches.
                recipient = db.scalars(
                    select(CampaignRecipient).where(CampaignRecipient.message_id == msg.id)
                ).first()
                if recipient:
                    if message_status == "delivered" and recipient.status == "sent":
                        recipient.status = "delivered"
                    elif message_status in ("failed", "undelivered") and recipient.status in (
                        "sent",
                        "delivered",
                    ):
                        recipient.status = "failed"
                        recipient.last_error = f"provider: {message_status}"
                db.commit()
                # Nudge open inboxes so delivery ticks update without a page
                # refresh (same channel the inbound path publishes to).
                try:
                    import json as _json

                    get_redis().publish(
                        f"org:{msg.organization_id}:conversations",
                        _json.dumps({"type": "update"}),
                    )
                except Exception:  # noqa: BLE001
                    pass

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Twilio — power dialler webhooks
# ---------------------------------------------------------------------------


@router.post("/twilio/dialler/twiml/{campaign_call_id}", response_class=PlainTextResponse)
async def dialler_twiml(
    campaign_call_id: uuid.UUID,
    request: Request,
) -> PlainTextResponse:
    """
    TwiML for the contact leg of a power-dialler call.
    Puts the contact into a Conference room; the agent's browser SDK joins the same room.
    """
    form = dict(await request.form())
    _store_webhook_bg(form.get("CallSid", str(uuid4())), "dialler.twiml", form)

    conference_name = f"dialler-{campaign_call_id}"
    base = settings.api_base_url.rstrip("/")

    response = VoiceResponse()
    dial = Dial()
    dial.conference(
        conference_name,
        start_conference_on_enter=True,
        end_conference_on_exit=True,  # contact hanging up ends the call
        wait_url="",  # silence while waiting for agent
        muted=False,
        record="record-from-start" if settings.twilio_validate_webhooks else "do-not-record",
        recording_status_callback=f"{base}/v1/webhooks/twilio/recording-status",
        recording_status_callback_method="POST",
        status_callback=f"{base}/v1/webhooks/twilio/dialler/conference-status",
        status_callback_event="start join leave end",
        status_callback_method="POST",
    )
    response.append(dial)
    return PlainTextResponse(str(response), media_type="text/xml")


def _store_webhook_bg(event_id: str, event_type: str, payload: dict) -> None:
    """Fire-and-forget webhook storage — used where we can't inject DB."""
    with SessionLocal() as db:
        event = WebhookEvent(
            provider="twilio",
            provider_event_id=event_id,
            event_type=event_type,
            received_at=datetime.now(UTC),
            raw_payload=payload,
        )
        db.add(event)
        try:
            db.commit()
        except Exception:
            db.rollback()


@router.post("/twilio/dialler/status", status_code=204)
async def dialler_status_callback(request: Request) -> Response:
    """
    Handles call-status events for power-dialler outbound calls.

    in-progress  → create Call record, link to CampaignCall, set agent on_call
    completed
    no-answer    → update Call record, start ACW timer, set agent acw
    busy
    failed
    """
    form = dict(await request.form())
    call_sid: str = form.get("CallSid", "")
    call_status: str = form.get("CallStatus", "")

    if not call_sid:
        return Response(status_code=204)

    r = get_redis()

    with SessionLocal() as db:
        # Look up dialler metadata stored by dial_next
        meta_key = f"dialler:twilio:{call_sid}"
        meta = r.hgetall(meta_key)
        if not meta:
            # Not a dialler call — ignore (handled by general status webhook)
            return Response(status_code=204)

        campaign_call_id = uuid.UUID(meta["campaign_call_id"])
        session_id = uuid.UUID(meta["session_id"])
        org_id = uuid.UUID(meta["org_id"])
        recipient_id = uuid.UUID(meta["recipient_id"])

        # Set RLS context — org_id is known from the dialler Redis metadata.
        set_org_context(db, org_id)

        campaign_call = db.get(CampaignCall, campaign_call_id)
        session = db.get(CampaignSession, session_id)
        recipient = db.get(CampaignRecipient, recipient_id)
        campaign = db.get(Campaign, campaign_call.campaign_id) if campaign_call else None

        if not campaign_call or not session:
            return Response(status_code=204)

        _store_webhook(
            db,
            provider_event_id=f"{call_sid}-{call_status}",
            event_type="dialler.call.status",
            raw=form,
            organization_id=org_id,
        )

        if call_status == "in-progress":
            # Create the Call record and link it
            existing_call = db.scalar(select(Call).where(Call.twilio_call_sid == call_sid))
            if not existing_call:
                contact_id = recipient.contact_id if recipient else None
                call = Call(
                    organization_id=org_id,
                    contact_id=contact_id,
                    direction="outbound",
                    call_type="pstn",
                    status="in-progress",
                    twilio_call_sid=call_sid,
                    from_number=form.get("From"),
                    to_number=form.get("To"),
                    started_at=datetime.now(UTC),
                    agent_user_id=session.agent_user_id,
                    conference_sid=form.get("ConferenceSid"),
                    payload=form,
                )
                db.add(call)
                db.flush()
                campaign_call.call_id = call.id

            # Update recipient counters (if not already done in dial_next)
            if recipient:
                recipient.last_attempt_at = datetime.now(UTC)

            state_call_id = campaign_call.call_id or (existing_call.id if existing_call else None)
            agent_state_set(
                r,
                session.agent_user_id,
                status=AgentStatus.on_call.value,
                current_campaign_call_id=str(campaign_call_id),
                # ACW polls GET /v1/calls/{id}/ai-notes by Call id (AD-4).
                current_call_id=str(state_call_id) if state_call_id else "",
            )
            r.hincrby(STATS_KEY.format(session.campaign_id), "connected", 1)

            _publish(
                r,
                org_id,
                {
                    "type": "call_started",
                    "agent_id": str(session.agent_user_id),
                    "call_sid": call_sid,
                    "campaign_id": str(session.campaign_id),
                },
            )

        elif call_status in ("completed", "no-answer", "busy", "failed", "canceled"):
            # Update the Call record
            call = db.scalar(select(Call).where(Call.twilio_call_sid == call_sid))
            if call:
                call.status = call_status
                duration_raw = form.get("CallDuration")
                if duration_raw:
                    call.duration_seconds = int(duration_raw)
                call.ended_at = datetime.now(UTC)

            acw_timeout = campaign.acw_timeout_seconds if campaign else 30

            # Start ACW timer — expiry will trigger dial_next via worker (B9)
            r.set(ACW_KEY.format(org_id, campaign_call_id), "1", ex=acw_timeout)

            acw_fields = {
                "status": AgentStatus.acw.value,
                "current_campaign_call_id": str(campaign_call_id),
            }
            if call:
                acw_fields["current_call_id"] = str(call.id)
            agent_state_set(r, session.agent_user_id, **acw_fields)

            duration = int(form.get("CallDuration", 0) or 0)
            _publish(
                r,
                org_id,
                {
                    "type": "call_ended",
                    "agent_id": str(session.agent_user_id),
                    "call_status": call_status,
                    "duration_seconds": duration,
                    "campaign_id": str(session.campaign_id),
                },
            )

            # Clean up the Twilio-SID lookup key now that the call is done
            r.delete(meta_key)

        db.commit()

    return Response(status_code=204)


@router.post("/twilio/dialler/amd", status_code=204)
async def dialler_amd_callback(request: Request) -> Response:
    """
    AMD (Answering Machine Detection) result callback.
    On machine detection: play voicemail, skip ACW, auto-advance.
    On human detection: no action — status callback drives normal ACW flow.
    """
    form = dict(await request.form())
    call_sid = form.get("CallSid", "")
    answered_by = form.get("AnsweredBy", "")  # human | machine_end_beep | machine_end_silence | ...

    MACHINE_OUTCOMES = {
        "machine_end_beep",
        "machine_end_silence",
        "machine_end_other",
        "machine_start",
    }

    if answered_by not in MACHINE_OUTCOMES:
        return Response(status_code=204)

    r = get_redis()
    meta = r.hgetall(f"dialler:twilio:{call_sid}")
    if not meta:
        return Response(status_code=204)

    campaign_call_id = uuid.UUID(meta["campaign_call_id"])
    session_id = uuid.UUID(meta["session_id"])
    org_id = uuid.UUID(meta["org_id"])

    with system_db_session(org_id) as db:
        campaign_call = db.get(CampaignCall, campaign_call_id)
        session = db.get(CampaignSession, session_id)

        if not campaign_call or not session:
            return Response(status_code=204)

        _store_webhook(
            db,
            provider_event_id=f"{call_sid}-amd-{answered_by}",
            event_type="dialler.amd",
            raw=form,
            organization_id=org_id,
        )

        campaign = db.get(Campaign, campaign_call.campaign_id)

        # Play voicemail if configured
        if campaign and campaign.voicemail_recording_url and campaign_call.call_id:
            call = db.get(Call, campaign_call.call_id)
            if call:
                try:
                    from twilio.rest import Client

                    client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
                    # Update the call's TwiML to play voicemail then hang up
                    response = VoiceResponse()
                    response.play(campaign.voicemail_recording_url)
                    response.hangup()
                    client.calls(call_sid).update(twiml=str(response))
                except Exception as exc:
                    log.warning("Voicemail drop failed for %s: %s", call_sid, exc)

        # Auto-disposition as voicemail, skip ACW
        campaign_call.disposition_code = "voicemail_left"
        campaign_call.acw_started_at = datetime.now(UTC)
        campaign_call.acw_completed_at = datetime.now(UTC)

        # Remove inflight guard
        from app.services.dialler import INFLIGHT_KEY

        r.srem(
            INFLIGHT_KEY.format(campaign_call.campaign_id), str(campaign_call.campaign_recipient_id)
        )

        agent_state_set(r, session.agent_user_id, status=AgentStatus.idle.value)

        db.commit()

        # Dial the next contact immediately (no ACW wait)
        dial_next(db, r, session)

    return Response(status_code=204)


@router.post("/twilio/dialler/conference-status", status_code=204)
async def dialler_conference_status(request: Request) -> Response:
    """
    Conference status callback — receives events for all dialler conferences.
    Used to capture the ConferenceSid (not sent in call status callbacks)
    so it can be stored for supervisor monitoring.
    """
    form = dict(await request.form())
    event = form.get("StatusCallbackEvent", "")
    conference_sid = form.get("ConferenceSid", "")
    conference_name = form.get("FriendlyName", "")

    if not conference_sid or not conference_name.startswith("dialler-"):
        return Response(status_code=204)

    raw_id = conference_name.removeprefix("dialler-")
    try:
        campaign_call_id = uuid.UUID(raw_id)
    except ValueError:
        return Response(status_code=204)

    # On conference-start or first participant join, store the ConferenceSid on the Call record
    if event in ("conference-start", "participant-join"):
        # Resolve org_id from the participant CallSid via the dialler Redis metadata.
        participant_call_sid = form.get("CallSid", "")
        r = get_redis()
        meta = r.hgetall(f"dialler:twilio:{participant_call_sid}") if participant_call_sid else {}
        org_id = uuid.UUID(meta["org_id"]) if meta.get("org_id") else None

        # The conference recording callback carries no To/From/CallSid to resolve
        # the org from — record the mapping now, while we know it (Story 2.2).
        if org_id:
            r.set(f"dialler:conf-org:{conference_sid}", str(org_id), ex=86400)
        else:
            log.warning(
                "dialler: no org resolvable for conference %s — its recording "
                "callback will be dropped",
                conference_sid,
            )

        with system_db_session(org_id) as db:
            campaign_call = db.get(CampaignCall, campaign_call_id)
            if campaign_call and campaign_call.call_id:
                call = db.get(Call, campaign_call.call_id)
                if call and not call.conference_sid:
                    call.conference_sid = conference_sid
                    db.commit()

    return Response(status_code=204)


@router.post("/twilio/recording-status", status_code=204)
async def twilio_recording_status(request: Request, background_tasks: BackgroundTasks) -> Response:
    """
    Recording-ready callback (conference recordings; Story 2.2, AD-4).

    Stores the RecordingSid/RecordingUrl on the Call, then — if the org holds
    ai_assist — triggers the AI call-notes pipeline (workflows queue; dev
    fallback BackgroundTask). Recording-ready, not call-completed, is the
    trigger: the RecordingUrl only exists once Twilio finishes the recording.
    """
    form = dict(await request.form())

    # This callback feeds a stored URL that the pipeline later fetches with the
    # org's Twilio subaccount credentials attached — it MUST be authenticated.
    if not _validate_signature(request, form):
        log.warning("Invalid Twilio signature on recording-status webhook")
        return Response(status_code=403)

    recording_sid = form.get("RecordingSid", "")
    recording_status = form.get("RecordingStatus", "")
    recording_url = form.get("RecordingUrl", "")
    conference_sid = form.get("ConferenceSid", "")
    call_sid = form.get("CallSid", "")

    if not recording_sid:
        return Response(status_code=204)
    # Defense in depth: never store (and later credential-fetch) a non-Twilio URL.
    if recording_url and not recording_url.startswith("https://api.twilio.com/"):
        log.warning("Rejecting non-Twilio RecordingUrl for %s", recording_sid)
        return Response(status_code=204)

    # Resolve the org: conference recordings carry no To/From/CallSid, so use
    # the conf-org mapping written at conference start; leg recordings (future)
    # can fall back to the dialler call meta.
    r = get_redis()
    org_raw = r.get(f"dialler:conf-org:{conference_sid}") if conference_sid else None
    if not org_raw and call_sid:
        meta = r.hgetall(f"dialler:twilio:{call_sid}")
        org_raw = meta.get("org_id") if meta else None
    if not org_raw:
        # Direct <Dial> recordings (softphone outbound): the org rides the
        # callback URL, embedded at TwiML time — the validated Twilio
        # signature covers query params, so it can't be forged.
        org_raw = request.query_params.get("org_id")
    try:
        org_id = uuid.UUID(org_raw) if org_raw else None
    except ValueError:
        org_id = None

    with system_db_session(org_id) as db:
        # Raw payload is the debug trail even when we can't resolve the org.
        event = _store_webhook(
            db,
            provider_event_id=f"{recording_sid}-{recording_status}",
            event_type="voice.recording",
            raw=form,
            organization_id=org_id,
        )
        db.commit()
        if event is None:
            # Twilio replay of an already-processed callback — never re-enqueue
            # (a second pipeline run is a second paid run).
            return Response(status_code=204)

        if recording_status != "completed" or not org_id or not recording_url:
            return Response(status_code=204)

        call = None
        if conference_sid:
            call = db.scalars(select(Call).where(Call.conference_sid == conference_sid)).first()
        if call is None and call_sid:
            call = db.scalars(select(Call).where(Call.twilio_call_sid == call_sid)).first()
        if call is None:
            return Response(status_code=204)

        call.recording_sid = recording_sid
        call.recording_url = recording_url
        db.commit()

        # Pipeline entry gate (AD-6): non-entitled orgs enqueue nothing.
        if not check_entitlement(db, org_id, SERVICE_AI_ASSIST):
            return Response(status_code=204)

        from app.services import ai_notes  # noqa: PLC0415 — keep AI deps off webhook import path

        triggered_at = datetime.now(UTC).timestamp()
        if settings.azure_service_bus_namespace or settings.azure_service_bus_connection_string:
            enqueue_workflow(
                {
                    "type": "ai_call_notes",
                    "call_id": str(call.id),
                    "org_id": str(org_id),
                    "triggered_at": triggered_at,
                }
            )
        else:
            background_tasks.add_task(
                ai_notes.run_ai_notes_pipeline, str(call.id), str(org_id), triggered_at
            )

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Generic webhook fallback (non-Twilio providers)
# ---------------------------------------------------------------------------


@router.post("/{provider}", response_model=WebhookAccepted, status_code=202)
async def receive_webhook(provider: str, request: Request) -> WebhookAccepted:
    # 'lead_webhook' rows key the lead endpoint's idempotency (uq provider +
    # provider_event_id); letting anonymous callers insert them here would let
    # anyone pre-squat keys so genuine lead deliveries get swallowed as replays.
    if provider == "lead_webhook":
        raise HTTPException(status_code=404, detail="Unknown provider")
    payload = await request.json()
    provider_event_id = str(
        payload.get("id") or payload.get("event_id") or payload.get("message_id") or uuid4()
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
        try:
            db.commit()
        except IntegrityError:
            # Duplicate delivery (same provider + provider_event_id) — idempotent:
            # return the id of the already-stored event instead of failing.
            db.rollback()
            existing = db.scalars(
                select(WebhookEvent).where(
                    WebhookEvent.provider == provider,
                    WebhookEvent.provider_event_id == provider_event_id,
                )
            ).first()
            return WebhookAccepted(id=str(existing.id))
        db.refresh(event)
        return WebhookAccepted(id=str(event.id))
