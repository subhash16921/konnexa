from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.db.session import get_db
from app.models.crm import Contact, ContactChannel
from app.models.dialler import CampaignCall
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
