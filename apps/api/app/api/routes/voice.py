from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from twilio.jwt.access_token import AccessToken
from twilio.jwt.access_token.grants import VoiceGrant
from twilio.twiml.voice_response import Dial, VoiceResponse

from app.api.deps import get_current_user, get_organization_id
from app.api.webhook_security import validate_twilio_signature
from app.core.config import settings
from app.core.permissions import require_min_role
from app.core.redis import get_async_redis, get_redis
from app.db.session import SessionLocal, get_db, set_org_context
from app.models.calls import Call
from app.models.identity import Membership, User
from app.services.call_routing import pick_inbound_agent
from app.services.call_visibility import can_view_call, sees_org_wide_calls, team_user_ids
from app.services.entitlements import (
    SERVICE_VOICE_IN,
    SERVICE_VOICE_OUT,
    check_entitlement,
    ensure_any_entitled,
    ensure_entitled,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["voice"])  # P2: inbound ACW

# Per-org Redis pub/sub channel for real-time call updates (SSE).
CALLS_CH = "org:{}:calls"


def _call_event(call: Call) -> dict:
    """Serialize a Call into the event shape the Calls view consumes."""
    return {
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
        "notes": (call.payload or {}).get("acw_notes"),
        "agent_user_id": str(call.agent_user_id) if call.agent_user_id else None,
    }


def _publish_call(r: redis_lib.Redis, org_id, call: Call) -> None:
    """Push a call update to the org's stream. Best-effort — never fail the request."""
    try:
        r.publish(CALLS_CH.format(org_id), json.dumps(_call_event(call)))
    except Exception:  # noqa: BLE001 — realtime is best-effort
        pass


VALID_AVAILABILITY = {"available", "busy", "break", "offline"}


# ── Token ─────────────────────────────────────────────────────────────────────


@router.get("/token")
def get_voice_token(
    # Viewer is read-only: no softphone registration, no dialling.
    current_user: tuple[User, Membership] = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> dict:
    """Return a short-lived Twilio Access Token for the browser Voice SDK."""
    # The token serves both directions; any voice service qualifies (trial = outbound only).
    ensure_any_entitled(db, organization_id, (SERVICE_VOICE_IN, SERVICE_VOICE_OUT))
    missing = [
        k
        for k, v in {
            "TWILIO_ACCOUNT_SID": settings.twilio_account_sid,
            "TWILIO_API_KEY_SID": settings.twilio_api_key_sid,
            "TWILIO_API_KEY_SECRET": settings.twilio_api_key_secret,
            "TWILIO_TWIML_APP_SID": settings.twilio_twiml_app_sid,
        }.items()
        if not v
    ]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Missing Twilio config: {', '.join(missing)}",
        )

    user, _ = current_user
    identity = str(user.id)

    token = AccessToken(
        settings.twilio_account_sid,
        settings.twilio_api_key_sid,
        settings.twilio_api_key_secret,
        identity=identity,
        ttl=21600,  # 6 hours — covers a full shift; tokenWillExpire fires before the tab wakes up
    )
    # Attach the outbound-dial capability only when the org holds voice:outbound.
    # An inbound-only org still gets a token (incoming), but the browser SDK
    # cannot place calls — the token IS the softphone's outbound gate.
    can_dial_out = check_entitlement(db, organization_id, SERVICE_VOICE_OUT)
    token.add_grant(
        VoiceGrant(
            outgoing_application_sid=settings.twilio_twiml_app_sid if can_dial_out else None,
            incoming_allow=True,
        )
    )

    return {"token": token.to_jwt(), "identity": identity, "organization_id": str(organization_id)}


# ── Availability ──────────────────────────────────────────────────────────────


class AvailabilityUpdate(BaseModel):
    status: str
    reason: str | None = None  # Not-Ready reason code, only for not-ready states


@router.patch("/availability")
def set_availability(
    body: AvailabilityUpdate,
    # Agent+ only: an "available" viewer would be routed live customer calls.
    current_user: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
) -> dict:
    """Set the calling agent's availability status (+ optional Not-Ready reason)."""
    if body.status not in VALID_AVAILABILITY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of: {', '.join(sorted(VALID_AVAILABILITY))}",
        )
    _, membership = current_user
    membership.availability_status = body.status
    # The reason (AUX code) only applies to not-ready states; clear it otherwise.
    membership.availability_reason = body.reason if body.status == "break" else None
    db.commit()
    return {
        "availability_status": membership.availability_status,
        "availability_reason": membership.availability_reason,
    }


@router.get("/availability")
def get_availability(
    current_user: tuple[User, Membership] = Depends(get_current_user),
) -> dict:
    """Get the calling agent's current availability status (+ Not-Ready reason)."""
    _, membership = current_user
    return {
        "availability_status": membership.availability_status,
        "availability_reason": membership.availability_reason,
    }


# ── TwiML for outbound browser calls ─────────────────────────────────────────


@router.post("/twiml", response_class=PlainTextResponse)
async def voice_twiml(request: Request) -> PlainTextResponse:
    """
    TwiML endpoint called by Twilio when a browser-initiated outbound call connects.

    Dialler path: if `campaign_call_id` is in the params, the agent browser is joining
    a power-dialler Conference room instead of making a direct PSTN call.

    Standard path: dials the `To` number directly.
    """
    form = dict(await request.form())
    if not validate_twilio_signature(request, form):
        log.warning("Invalid Twilio signature on voice TwiML webhook")
        return PlainTextResponse("", status_code=403)
    to_number: str = form.get("To", "")
    campaign_call_id: str = form.get("campaign_call_id", "")
    # org_id passed by the browser SDK so the action callback can set RLS context
    org_id_param: str = form.get("OrgId", "")

    response = VoiceResponse()

    if campaign_call_id:
        # Agent joins the dialler Conference for this call
        conference_name = f"dialler-{campaign_call_id}"
        dial = Dial()
        dial.conference(
            conference_name,
            start_conference_on_enter=True,
            end_conference_on_exit=False,  # agent leaving doesn't end the call
            wait_url="",
            muted=False,
        )
        response.append(dial)
    elif to_number:
        # Defense in depth: even with a token, refuse the direct PSTN dial unless
        # the org (embedded by the SDK at mint time) holds voice:outbound.
        if org_id_param:
            with SessionLocal() as _db:
                if not check_entitlement(_db, org_id_param, SERVICE_VOICE_OUT):
                    response.say("Outbound calling is not enabled for this account.")
                    return PlainTextResponse(str(response), media_type="text/xml")
        caller_id: str = settings.twilio_from_number or ""
        # Embed org_id in the action URL so outbound_call_status can set RLS context.
        action_url = (
            f"/v1/voice/calls/status?org_id={org_id_param}"
            if org_id_param
            else "/v1/voice/calls/status"
        )
        # Record the call so the AI-notes pipeline has audio to work with
        # (Story 2.2 — the dialler records; the plain softphone path never
        # did, so no outbound softphone call could produce an AI note).
        # Same dev gate as the dialler: unsigned local setups don't record.
        recording_kwargs: dict = {}
        if settings.twilio_validate_webhooks:
            base = settings.api_base_url.rstrip("/")
            callback = f"{base}/v1/webhooks/twilio/recording-status"
            if org_id_param:
                # Direct <Dial> recordings carry no conference mapping to
                # resolve the org — embed it in the callback URL (Twilio's
                # signature covers query params, so this is tamper-proof).
                callback += f"?org_id={org_id_param}"
            recording_kwargs = dict(
                record="record-from-answer",
                recording_status_callback=callback,
                recording_status_callback_method="POST",
            )
        dial = Dial(
            caller_id=caller_id,
            answer_on_bridge=True,
            action=action_url,
            method="POST",
            **recording_kwargs,
        )
        dial.number(to_number)
        response.append(dial)
    else:
        response.say("No destination number provided.")

    return PlainTextResponse(str(response), media_type="text/xml")


@router.post("/calls/status", response_class=PlainTextResponse)
async def outbound_call_status(request: Request) -> PlainTextResponse:
    """Twilio <Dial> action callback — records the outbound call's final status
    and duration on the Call record (matched by the parent CallSid)."""
    form = dict(await request.form())
    if not validate_twilio_signature(request, form):
        log.warning("Invalid Twilio signature on outbound call-status webhook")
        return PlainTextResponse("", status_code=403)
    call_sid = form.get("CallSid", "")
    dial_status = form.get("DialCallStatus")  # completed|busy|no-answer|failed|canceled
    dial_duration = form.get("DialCallDuration")
    # org_id is embedded in the action URL by voice_twiml so we can set RLS context
    org_id_param = request.query_params.get("org_id", "")
    if call_sid and org_id_param:
        with SessionLocal() as db:
            set_org_context(db, org_id_param)
            call = db.scalar(select(Call).where(Call.twilio_call_sid == call_sid))
            if call:
                if dial_status:
                    call.status = dial_status
                if dial_duration and dial_duration.isdigit():
                    call.duration_seconds = int(dial_duration)
                call.ended_at = datetime.now(UTC)
                db.commit()
                _publish_call(get_redis(), call.organization_id, call)
    return PlainTextResponse(str(VoiceResponse()), media_type="text/xml")


@router.get("/calls/stream")
async def calls_stream(
    request: Request,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE stream of real-time call updates for the caller's org.

    Each data frame is a JSON Call event (see _call_event). Sends a keepalive
    comment every 15 s to survive proxy idle timeouts.
    """
    user, membership = current
    channel = CALLS_CH.format(membership.organization_id)
    # Mirror the call-log scoping: agents/viewers only receive frames for
    # their own + unattributed calls — and team supervisors only their team's —
    # or the live feed would repopulate the very rows the list hides (and leak
    # colleagues' wrap-up notes). allowed_ids None = unrestricted; else a frame
    # passes when its agent is NULL or in the set (computed once at connect;
    # team membership changes require a reconnect, same as role changes).
    org_wide = sees_org_wide_calls(membership)
    team_ids = team_user_ids(db, membership)
    allowed_ids: set[str] | None = None
    if not org_wide:
        allowed_ids = {str(user.id)}
    elif team_ids is not None:
        allowed_ids = {str(i) for i in team_ids}

    async def event_generator():
        async_r = get_async_redis()
        pubsub = async_r.pubsub()
        await pubsub.subscribe(channel)
        last_keepalive = asyncio.get_event_loop().time()
        try:
            while True:
                if await request.is_disconnected():
                    break
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                now = asyncio.get_event_loop().time()
                if message and message.get("type") == "message":
                    if allowed_ids is not None:
                        try:
                            frame_agent = json.loads(message["data"]).get("agent_user_id")
                        except (ValueError, TypeError, AttributeError):
                            frame_agent = None
                        if frame_agent is not None and frame_agent not in allowed_ids:
                            continue
                    yield f"data: {message['data']}\n\n"
                    last_keepalive = now
                elif now - last_keepalive >= 15:
                    yield ": keepalive\n\n"
                    last_keepalive = now
                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            pass
        finally:
            await pubsub.unsubscribe(channel)
            await async_r.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ── TwiML for inbound calls → route to available agent ───────────────────────


@router.post("/twiml/inbound", response_class=PlainTextResponse)
async def voice_twiml_inbound(request: Request) -> PlainTextResponse:
    """
    TwiML endpoint for inbound PSTN calls. Finds the first available agent
    in the org and routes the call to their browser client via <Dial><Client>.
    Falls back to a hold message if no agent is available.
    Creates a Call record so the agent can enter ACW after the call ends.
    """
    form = dict(await request.form())
    if not validate_twilio_signature(request, form):
        log.warning("Invalid Twilio signature on inbound voice TwiML webhook")
        return PlainTextResponse("", status_code=403)
    to_number: str = form.get("To", "")
    from_number: str = form.get("From", "")
    call_sid: str = form.get("CallSid", "")

    with SessionLocal() as db:
        from app.models.messaging import ChannelAccount

        # Try to find the org via the called number's channel account
        account = db.scalars(
            select(ChannelAccount).where(
                ChannelAccount.provider_account_id == to_number,
                ChannelAccount.status == "active",
            )
        ).first()

        agent_identity: str | None = None
        membership = None
        routed_org_id: uuid.UUID | None = None
        caller_contact_id: uuid.UUID | None = None

        if account:
            # Sticky-agent routing lives in services/call_routing.py — shared
            # with the provisioned-number webhook path so both behave the same.
            from app.models.crm import ContactChannel

            if from_number:
                set_org_context(db, account.organization_id)
                caller_contact_id = db.scalar(
                    select(ContactChannel.contact_id)
                    .where(
                        ContactChannel.organization_id == account.organization_id,
                        ContactChannel.channel_value == from_number,
                    )
                    .limit(1)
                )
            membership = pick_inbound_agent(
                db,
                account.organization_id,
                from_number=from_number or None,
                caller_contact_id=caller_contact_id,
                required_skill=(account.settings or {}).get("required_skill"),
            )
            if membership:
                agent_identity = str(membership.user_id)
                routed_org_id = account.organization_id
        else:
            membership = db.scalars(
                select(Membership).where(
                    Membership.status == "active",
                    Membership.availability_status == "available",
                )
            ).first()
            if membership:
                agent_identity = str(membership.user_id)
                routed_org_id = membership.organization_id

        # Create a Call record so the agent can submit ACW disposition after the call.
        # set_org_context must be called before any write — channel_accounts SELECT is
        # unrestricted (migration 202606290003) but calls INSERT requires tenant context.
        if agent_identity and routed_org_id and call_sid:
            set_org_context(db, routed_org_id)
            call = Call(
                organization_id=routed_org_id,
                direction="inbound",
                call_type="pstn",
                status="ringing",
                from_number=from_number or None,
                to_number=to_number or None,
                contact_id=caller_contact_id,
                agent_user_id=membership.user_id if membership else None,
                twilio_call_sid=call_sid,
                started_at=datetime.now(UTC),
            )
            db.add(call)
            db.commit()
            # set_config(..., TRUE) is transaction-local — re-establish after commit
            set_org_context(db, routed_org_id)
            db.refresh(call)
            _publish_call(get_redis(), routed_org_id, call)

    response = VoiceResponse()
    if agent_identity and routed_org_id:
        # Embed org_id in the action URL so inbound_complete can set RLS context
        # without a cross-org lookup.
        action_url = f"/v1/voice/twiml/inbound/complete?org_id={routed_org_id}"
        dial = Dial(answer_on_bridge=True, action=action_url)
        dial.client(agent_identity)
        response.append(dial)
    else:
        response.say(
            "All agents are currently unavailable. Please leave a message after the tone "
            "or call back later."
        )
        response.hangup()

    return PlainTextResponse(str(response), media_type="text/xml")


@router.post("/twiml/inbound/complete", response_class=PlainTextResponse)
async def voice_twiml_inbound_complete(request: Request) -> PlainTextResponse:
    """
    Called by Twilio when the inbound <Dial> leg ends.
    Updates the Call record so the SSE stream signals the agent to enter ACW.
    org_id is carried in the query string (embedded by voice_twiml_inbound) so we
    can set RLS context without a cross-tenant lookup.
    """
    form = dict(await request.form())
    if not validate_twilio_signature(request, form):
        log.warning("Invalid Twilio signature on inbound-complete webhook")
        return PlainTextResponse("", status_code=403)
    call_sid: str = form.get("CallSid", "")
    dial_status: str = form.get("DialCallStatus", "completed")
    dial_duration: str = form.get("DialCallDuration", "")
    org_id_param: str = request.query_params.get("org_id", "")

    if call_sid and org_id_param:
        with SessionLocal() as db:
            set_org_context(db, org_id_param)
            call = db.scalars(select(Call).where(Call.twilio_call_sid == call_sid)).first()
            if call:
                call.status = dial_status
                if dial_duration and dial_duration.isdigit():
                    call.duration_seconds = int(dial_duration)
                call.ended_at = datetime.now(UTC)
                db.commit()
                _publish_call(get_redis(), call.organization_id, call)

    return PlainTextResponse(str(VoiceResponse()), media_type="text/xml")


# ── Record outbound call ──────────────────────────────────────────────────────


@router.post("/calls")
def create_outbound_call(
    payload: dict,
    current_user: tuple[User, Membership] = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> dict:
    """Record an outbound call initiated from the browser softphone."""
    ensure_entitled(db, organization_id, SERVICE_VOICE_OUT)
    user, _membership = current_user
    call = Call(
        organization_id=organization_id,
        contact_id=payload.get("contact_id"),
        direction="outbound",
        call_type="webrtc",
        status="initiated",
        # Attribution: powers agent-scoped call history, per-agent reports,
        # and sticky routing for callbacks to numbers this agent dialled.
        agent_user_id=user.id,
        from_number=payload.get("from_number") or settings.twilio_from_number,
        to_number=payload.get("to_number"),
        twilio_call_sid=payload.get("twilio_call_sid"),
        started_at=datetime.now(UTC),
    )
    db.add(call)
    db.commit()
    db.refresh(call)
    _publish_call(r, organization_id, call)
    return {"id": str(call.id), "status": call.status}


class DispositionUpdate(BaseModel):
    disposition: str | None = None
    notes: str | None = None


@router.post("/calls/{call_id}/disposition")
def set_call_disposition(
    call_id: uuid.UUID,
    body: DispositionUpdate,
    current_user: tuple[User, Membership] = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> dict:
    """After-Call Work: record the call's disposition (+ wrap-up notes)."""
    user, membership = current_user
    call = db.get(Call, call_id)
    if (
        call is None
        or call.organization_id != organization_id
        # Same rule as the call log — an agent only wraps up their own calls.
        or not can_view_call(db, call, user, membership)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    if body.disposition is not None:
        call.disposition = body.disposition
    if body.notes:
        payload = dict(call.payload or {})
        payload["acw_notes"] = body.notes
        call.payload = payload
    db.commit()
    _publish_call(r, organization_id, call)
    return {"id": str(call.id), "disposition": call.disposition}
