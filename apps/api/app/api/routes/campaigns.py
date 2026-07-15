from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.crm import Contact, ContactChannel, ContactTag
from app.models.dialler import CampaignCall, DNCEntry
from app.models.templates import Campaign, CampaignRecipient
from app.schemas.common import decode_cursor
from app.schemas.templates import (
    CampaignCreate,
    CampaignRead,
    CampaignRecipientRead,
    CampaignUpdate,
)

router = APIRouter(prefix="/campaigns", tags=["campaigns"])

_DEFAULT_LIMIT = 50


@router.get("", response_model=list[CampaignRead])
def list_campaigns(
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_DEFAULT_LIMIT, ge=1, le=200),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Campaign]:
    stmt = (
        select(Campaign)
        .where(Campaign.organization_id == organization_id)
        .order_by(Campaign.created_at.desc(), Campaign.id.desc())
        .limit(limit)
    )
    if after:
        try:
            ts_val, id_val = decode_cursor(after)
            cursor_ts = datetime.fromisoformat(ts_val).replace(tzinfo=UTC)
            cursor_id = uuid.UUID(id_val)
            stmt = stmt.where(
                or_(
                    Campaign.created_at < cursor_ts,
                    and_(Campaign.created_at == cursor_ts, Campaign.id < cursor_id),
                )
            )
        except Exception:
            pass
    return list(db.scalars(stmt))


@router.post("", response_model=CampaignRead, status_code=201)
def create_campaign(
    payload: CampaignCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Campaign:
    campaign = Campaign(organization_id=organization_id, **payload.model_dump())
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


@router.get("/{campaign_id}", response_model=CampaignRead)
def get_campaign(
    campaign_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Campaign:
    campaign = db.scalar(
        select(Campaign).where(
            Campaign.id == campaign_id,
            Campaign.organization_id == organization_id,
        )
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.patch("/{campaign_id}", response_model=CampaignRead)
def update_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignUpdate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Campaign:
    campaign = db.scalar(
        select(Campaign).where(
            Campaign.id == campaign_id,
            Campaign.organization_id == organization_id,
        )
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(campaign, field, value)
    db.commit()
    db.refresh(campaign)
    return campaign


_RECIPIENTS_DEFAULT_LIMIT = 100


@router.get("/{campaign_id}/recipients", response_model=list[CampaignRecipientRead])
def list_campaign_recipients(
    campaign_id: uuid.UUID,
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_RECIPIENTS_DEFAULT_LIMIT, ge=1, le=500),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[CampaignRecipientRead]:
    campaign = db.scalar(
        select(Campaign).where(
            Campaign.id == campaign_id,
            Campaign.organization_id == organization_id,
        )
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    recipients_stmt = (
        select(
            CampaignRecipient,
            Contact.display_name,
            ContactChannel.channel_value.label("phone"),
        )
        .join(Contact, Contact.id == CampaignRecipient.contact_id)
        .outerjoin(
            ContactChannel,
            and_(
                ContactChannel.contact_id == CampaignRecipient.contact_id,
                ContactChannel.channel_type == "voice",
                ContactChannel.is_primary.is_(True),
            ),
        )
        .where(
            CampaignRecipient.campaign_id == campaign_id,
            CampaignRecipient.organization_id == organization_id,
        )
        .order_by(
            CampaignRecipient.status,
            CampaignRecipient.created_at.desc(),
            CampaignRecipient.id.desc(),
        )
        .limit(limit)
    )

    if after:
        try:
            status_val, ts_val, id_val = decode_cursor(after)
            cursor_ts = datetime.fromisoformat(ts_val).replace(tzinfo=UTC)
            cursor_id = uuid.UUID(id_val)
            recipients_stmt = recipients_stmt.where(
                or_(
                    CampaignRecipient.status > status_val,
                    and_(
                        CampaignRecipient.status == status_val,
                        CampaignRecipient.created_at < cursor_ts,
                    ),
                    and_(
                        CampaignRecipient.status == status_val,
                        CampaignRecipient.created_at == cursor_ts,
                        CampaignRecipient.id < cursor_id,
                    ),
                )
            )
        except Exception:
            pass

    rows = db.execute(recipients_stmt).all()

    # Latest disposition per recipient from campaign_calls
    call_rows = db.execute(
        select(CampaignCall.campaign_recipient_id, CampaignCall.disposition_code)
        .where(
            CampaignCall.campaign_id == campaign_id,
            CampaignCall.disposition_code.isnot(None),
        )
        .order_by(CampaignCall.created_at.desc())
    ).all()
    latest_disposition: dict[uuid.UUID, str] = {}
    for cr_id, code in call_rows:
        if cr_id not in latest_disposition:
            latest_disposition[cr_id] = code

    result = []
    for row in rows:
        recipient: CampaignRecipient = row[0]
        result.append(
            CampaignRecipientRead(
                id=recipient.id,
                contact_id=recipient.contact_id,
                display_name=row.display_name,
                phone=row.phone,
                status=recipient.status,
                attempt_count=recipient.attempt_count,
                daily_attempt_count=recipient.daily_attempt_count,
                is_dnc=recipient.is_dnc,
                last_attempt_at=recipient.last_attempt_at,
                disposition_code=latest_disposition.get(recipient.id),
            )
        )
    return result


class AudienceFilter(BaseModel):
    """Enrol contacts into a campaign by attribute filter (segments v1)."""

    lifecycle_stage: str | None = None
    source: str | None = None
    tag_ids: list[uuid.UUID] = Field(default_factory=list)
    preview: bool = False  # true = count only, enrol nothing


class AudienceResult(BaseModel):
    matched: int
    enrolled: int
    skipped_already_enrolled: int
    flagged_dnc: int


@router.post("/{campaign_id}/audience", response_model=AudienceResult)
def enrol_audience(
    campaign_id: uuid.UUID,
    payload: AudienceFilter,
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> AudienceResult:
    """Filter contacts by stage/source/tags and enrol them as recipients.

    DNC-listed numbers are enrolled but flagged is_dnc — the send engine
    skips them with a visible reason instead of silently dropping them.
    """
    _, membership = auth
    organization_id = membership.organization_id
    campaign = db.scalar(
        select(Campaign).where(
            Campaign.id == campaign_id, Campaign.organization_id == organization_id
        )
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    if not (payload.lifecycle_stage or payload.source or payload.tag_ids):
        raise HTTPException(status_code=422, detail="At least one filter is required")

    stmt = select(Contact).where(
        Contact.organization_id == organization_id,
        Contact.deleted_at.is_(None),
    )
    if payload.lifecycle_stage:
        stmt = stmt.where(Contact.lifecycle_stage == payload.lifecycle_stage)
    if payload.source:
        stmt = stmt.where(Contact.source == payload.source)
    if payload.tag_ids:
        stmt = stmt.where(
            Contact.id.in_(
                select(ContactTag.contact_id).where(ContactTag.tag_id.in_(payload.tag_ids))
            )
        )
    contacts = list(db.scalars(stmt))
    if payload.preview:
        return AudienceResult(
            matched=len(contacts), enrolled=0, skipped_already_enrolled=0, flagged_dnc=0
        )

    already = set(
        db.scalars(
            select(CampaignRecipient.contact_id).where(
                CampaignRecipient.campaign_id == campaign.id
            )
        )
    )
    dnc_phones = set(
        db.scalars(select(DNCEntry.phone).where(DNCEntry.organization_id == organization_id))
    )
    contact_phones: dict[uuid.UUID, set[str]] = {}
    if dnc_phones and contacts:
        rows = db.execute(
            select(ContactChannel.contact_id, ContactChannel.channel_value).where(
                ContactChannel.contact_id.in_([c.id for c in contacts])
            )
        ).all()
        for cid, value in rows:
            contact_phones.setdefault(cid, set()).add(value)

    enrolled = 0
    skipped = 0
    flagged = 0
    for contact in contacts:
        if contact.id in already:
            skipped += 1
            continue
        is_dnc = bool(dnc_phones & contact_phones.get(contact.id, set()))
        db.add(
            CampaignRecipient(
                organization_id=organization_id,
                campaign_id=campaign.id,
                contact_id=contact.id,
                status="pending",
                is_dnc=is_dnc,
            )
        )
        enrolled += 1
        if is_dnc:
            flagged += 1

    campaign.audience_filter = {
        **(campaign.audience_filter or {}),
        "last_enrolment": {
            "lifecycle_stage": payload.lifecycle_stage,
            "source": payload.source,
            "tag_ids": [str(t) for t in payload.tag_ids],
            "matched": len(contacts),
            "enrolled": enrolled,
            "at": datetime.now(UTC).isoformat(),
        },
    }
    db.commit()
    return AudienceResult(
        matched=len(contacts),
        enrolled=enrolled,
        skipped_already_enrolled=skipped,
        flagged_dnc=flagged,
    )
