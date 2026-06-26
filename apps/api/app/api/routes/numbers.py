from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.identity import Organization
from app.services import twilio_numbers

log = logging.getLogger(__name__)

router = APIRouter(prefix="/numbers", tags=["numbers"])


class AssignNumberRequest(BaseModel):
    phone_number: str = Field(min_length=5, max_length=20, description="E.164, e.g. +16168982171")
    channel_types: list[str] = Field(default_factory=lambda: list(twilio_numbers.DEFAULT_CHANNELS))


class AssignNumberResponse(BaseModel):
    phone_number: str
    channel_types: list[str]
    sms_webhook: str
    voice_webhook: str


@router.post("/assign", response_model=AssignNumberResponse, status_code=201)
def assign_number(
    payload: AssignNumberRequest,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssignNumberResponse:
    """Admin-only: assign an owned Twilio number to the caller's org.

    Creates ChannelAccount rows (mapping the number to the org for inbound
    routing) and points the number's SMS/Voice webhooks at this environment.
    """
    _user, membership = current
    if membership.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")

    org = db.get(Organization, membership.organization_id)
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")

    try:
        twilio_numbers.assign_number_to_org(
            db,
            org=org,
            phone_number=payload.phone_number,
            channel_types=tuple(payload.channel_types),
        )
    except twilio_numbers.NumberAssignmentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    urls = twilio_numbers.webhook_urls()
    return AssignNumberResponse(
        phone_number=payload.phone_number,
        channel_types=payload.channel_types,
        sms_webhook=urls.sms,
        voice_webhook=urls.voice,
    )
