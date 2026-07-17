from __future__ import annotations

import logging
import urllib.parse
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.audit_logs import write_audit_log
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.identity import Organization
from app.models.messaging import ChannelAccount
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


class PhoneNumberEntry(BaseModel):
    phone_number: str
    channel_types: list[str]
    status: str


class PhoneNumberListResponse(BaseModel):
    items: list[PhoneNumberEntry]
    sms_webhook: str
    voice_webhook: str


@router.get("", response_model=PhoneNumberListResponse)
def list_numbers(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PhoneNumberListResponse:
    """List all phone numbers assigned to the caller's org."""
    _user, membership = current

    rows = db.scalars(
        select(ChannelAccount).where(
            ChannelAccount.organization_id == membership.organization_id,
        )
    ).all()

    # Group by phone number (provider_account_id)
    grouped: dict[str, PhoneNumberEntry] = {}
    for row in rows:
        num = row.provider_account_id
        if num not in grouped:
            grouped[num] = PhoneNumberEntry(
                phone_number=num,
                channel_types=[],
                status=row.status,
            )
        grouped[num].channel_types.append(row.channel_type)
        # A number is active if any channel is active
        if row.status == "active":
            grouped[num].status = "active"

    # Webhook URLs are provisioning plumbing — management data, not agent
    # workspace data (they leak infra endpoints via the network tab).
    is_manager = membership.role in ("owner", "admin")
    urls = twilio_numbers.webhook_urls() if is_manager else None
    return PhoneNumberListResponse(
        items=list(grouped.values()),
        sms_webhook=urls.sms if urls else "",
        voice_webhook=urls.voice if urls else "",
    )


@router.post("/assign", response_model=AssignNumberResponse, status_code=201)
def assign_number(
    payload: AssignNumberRequest,
    # require_role, not a hand-rolled `!= "admin"`: the literal comparison
    # locked out the OWNER role — the very first thing every new org's owner
    # does is assign their number (found live by Customer Zero).
    current: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> AssignNumberResponse:
    """Owner/admin: assign an owned Twilio number to the caller's org."""
    user, membership = current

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

    write_audit_log(
        db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="number.assigned",
        target_type="phone_number",
        payload={"phone_number": payload.phone_number, "channels": list(payload.channel_types)},
    )
    db.commit()
    urls = twilio_numbers.webhook_urls()
    return AssignNumberResponse(
        phone_number=payload.phone_number,
        channel_types=payload.channel_types,
        sms_webhook=urls.sms,
        voice_webhook=urls.voice,
    )


@router.delete("/{phone_number}", status_code=204)
def remove_number(
    phone_number: str,
    current: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    """Owner/admin: deactivate all channel accounts for this phone number."""
    user, membership = current

    # phone_number may arrive URL-encoded (e.g. %2B44...)
    decoded = urllib.parse.unquote(phone_number)

    rows = db.scalars(
        select(ChannelAccount).where(
            ChannelAccount.organization_id == membership.organization_id,
            ChannelAccount.provider_account_id == decoded,
        )
    ).all()

    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Number not found")

    for row in rows:
        row.status = "inactive"
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="number.removed",
        target_type="phone_number",
        payload={"phone_number": decoded},
    )
    db.commit()
    log.info("Deactivated number %s for org %s", decoded, membership.organization_id)


class ChannelAccountEntry(BaseModel):
    id: uuid.UUID
    channel_type: str
    phone_number: str
    status: str
    required_skill: str | None = None


class RequiredSkillWrite(BaseModel):
    required_skill: str | None = None


@router.get("/accounts", response_model=list[ChannelAccountEntry])
def list_channel_accounts(
    channel_type: str | None = None,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ChannelAccountEntry]:
    """Active sending accounts (one per number+channel) — powers the
    multi-number "send from" pickers on conversations and campaigns."""
    _user, membership = current
    stmt = select(ChannelAccount).where(
        ChannelAccount.organization_id == membership.organization_id,
        ChannelAccount.status == "active",
    )
    if channel_type:
        stmt = stmt.where(ChannelAccount.channel_type == channel_type)
    return [
        ChannelAccountEntry(
            id=row.id,
            channel_type=row.channel_type,
            phone_number=row.provider_account_id,
            status=row.status,
            required_skill=(row.settings or {}).get("required_skill"),
        )
        for row in db.scalars(stmt)
    ]


@router.patch("/accounts/{account_id}/skill", response_model=ChannelAccountEntry)
def set_required_skill(
    account_id: uuid.UUID,
    payload: RequiredSkillWrite,
    current: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> ChannelAccountEntry:
    """Route inbound calls to this number preferentially to agents with the
    given skill (owner/admin). Clearing it (null) restores plain routing."""
    _user, membership = current
    account = db.scalar(
        select(ChannelAccount).where(
            ChannelAccount.id == account_id,
            ChannelAccount.organization_id == membership.organization_id,
        )
    )
    if not account:
        raise HTTPException(status_code=404, detail="Number not found")
    skill = (payload.required_skill or "").strip().lower() or None
    settings = dict(account.settings or {})
    if skill:
        settings["required_skill"] = skill
    else:
        settings.pop("required_skill", None)
    account.settings = settings
    db.commit()
    db.refresh(account)
    return ChannelAccountEntry(
        id=account.id,
        channel_type=account.channel_type,
        phone_number=account.provider_account_id,
        status=account.status,
        required_skill=(account.settings or {}).get("required_skill"),
    )
