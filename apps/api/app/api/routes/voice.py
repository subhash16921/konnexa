from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session
from twilio.jwt.access_token import AccessToken
from twilio.jwt.access_token.grants import VoiceGrant
from twilio.twiml.voice_response import Dial, VoiceResponse

from app.api.deps import get_current_user, get_organization_id
from app.models.identity import Membership, User
from app.core.config import settings
from app.db.session import get_db
from app.models.calls import Call

router = APIRouter(prefix="/voice", tags=["voice"])


@router.get("/token")
def get_voice_token(
    current_user: tuple[User, Membership] = Depends(get_current_user),
    organization_id: uuid.UUID = Depends(get_organization_id),
) -> dict:
    """Return a short-lived Twilio Access Token for the browser Voice SDK."""
    missing = [
        k for k, v in {
            "TWILIO_ACCOUNT_SID": settings.twilio_account_sid,
            "TWILIO_API_KEY_SID": settings.twilio_api_key_sid,
            "TWILIO_API_KEY_SECRET": settings.twilio_api_key_secret,
            "TWILIO_TWIML_APP_SID": settings.twilio_twiml_app_sid,
        }.items() if not v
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
        ttl=3600,
    )
    token.add_grant(VoiceGrant(outgoing_application_sid=settings.twilio_twiml_app_sid, incoming_allow=True))

    return {"token": token.to_jwt(), "identity": identity}


@router.post("/twiml", response_class=PlainTextResponse)
async def voice_twiml(request: Request) -> PlainTextResponse:
    """
    TwiML endpoint called by Twilio when a browser-initiated call connects.
    The `To` parameter contains the destination phone number.
    `From` on browser calls is a client identity string, not a phone number,
    so we use the configured Twilio number as the caller ID.
    """
    form = dict(await request.form())
    to_number: str = form.get("To", "")
    caller_id: str = settings.twilio_from_number or ""

    response = VoiceResponse()
    if to_number:
        dial = Dial(caller_id=caller_id, answer_on_bridge=True)
        dial.number(to_number)
        response.append(dial)
    else:
        response.say("No destination number provided.")

    return PlainTextResponse(str(response), media_type="text/xml")


@router.post("/calls")
def create_outbound_call(
    payload: dict,
    current_user: tuple[User, Membership] = Depends(get_current_user),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> dict:
    """Record an outbound call initiated from the browser softphone."""
    call = Call(
        organization_id=organization_id,
        contact_id=payload.get("contact_id"),
        direction="outbound",
        call_type="webrtc",
        status="initiated",
        from_number=payload.get("from_number"),
        to_number=payload.get("to_number"),
        twilio_call_sid=payload.get("twilio_call_sid"),
        started_at=datetime.now(UTC),
    )
    db.add(call)
    db.commit()
    db.refresh(call)
    return {"id": str(call.id), "status": call.status}
