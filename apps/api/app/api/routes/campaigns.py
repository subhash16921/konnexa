from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.crm import Contact, ContactChannel, ContactTag
from app.models.dialler import CampaignCall, DNCEntry
from app.models.messaging import ChannelAccount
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
    # Campaign setup is a manager function (NeoDove norm) — and calling hours/
    # timezone are TRAI compliance surface, not agent workspace.
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> Campaign:
    _, membership = auth
    organization_id = membership.organization_id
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
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> Campaign:
    _, membership = auth
    organization_id = membership.organization_id
    campaign = db.scalar(
        select(Campaign).where(
            Campaign.id == campaign_id,
            Campaign.organization_id == organization_id,
        )
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    updates = payload.model_dump(exclude_unset=True)
    # A send-from number must belong to THIS org and channel — never trust a
    # raw channel_account_id (channel_accounts SELECT is unrestricted, so a
    # foreign id would otherwise send from another tenant's number).
    if updates.get("channel_account_id") is not None:
        acct = db.scalar(
            select(ChannelAccount).where(
                ChannelAccount.id == updates["channel_account_id"],
                ChannelAccount.organization_id == organization_id,
                ChannelAccount.channel_type == campaign.campaign_type,
                ChannelAccount.status == "active",
            )
        )
        if acct is None:
            raise HTTPException(
                status_code=422,
                detail="channel_account_id is not an active account for this campaign's channel",
            )
    for field, value in updates.items():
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
    # The lead list is the business asset: name+phone at 500/page is PII at
    # scale. Agents work leads one at a time through the dialler instead.
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> list[CampaignRecipientRead]:
    _, membership = auth
    organization_id = membership.organization_id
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
    # A finished campaign can never re-activate — enrolled rows would sit
    # pending forever and skew stats.
    if campaign.status in ("completed", "archived", "cancelled"):
        raise HTTPException(
            status_code=409, detail=f"Cannot add audience to a {campaign.status} campaign"
        )
    if not (payload.lifecycle_stage or payload.source or payload.tag_ids):
        raise HTTPException(status_code=422, detail="At least one filter is required")

    # Fully set-based: no Contact ORM rows are loaded and no id lists are
    # bound, so a 100k-contact segment enrols in one INSERT…SELECT instead
    # of timing out (and never hits Postgres's bind-parameter ceiling).
    filters = [
        Contact.organization_id == organization_id,
        Contact.deleted_at.is_(None),
        # Opted-out contacts are never bulk-messaged (consent > reach).
        Contact.consent_status != "opted_out",
    ]
    if payload.lifecycle_stage:
        filters.append(Contact.lifecycle_stage == payload.lifecycle_stage)
    if payload.source:
        filters.append(Contact.source == payload.source)
    if payload.tag_ids:
        filters.append(
            Contact.id.in_(
                select(ContactTag.contact_id).where(ContactTag.tag_id.in_(payload.tag_ids))
            )
        )

    matched = db.scalar(select(func.count()).select_from(Contact).where(*filters)) or 0
    if payload.preview:
        return AudienceResult(
            matched=matched, enrolled=0, skipped_already_enrolled=0, flagged_dnc=0
        )

    # is_dnc computed in-database: any of the contact's numbers on the org DNC list.
    is_dnc_expr = (
        select(literal(1))
        .select_from(ContactChannel)
        .join(
            DNCEntry,
            and_(
                DNCEntry.phone == ContactChannel.channel_value,
                DNCEntry.organization_id == organization_id,
            ),
        )
        .where(ContactChannel.contact_id == Contact.id)
        .exists()
    )
    source_select = select(
        func.gen_random_uuid(),
        literal(organization_id),
        literal(campaign.id),
        Contact.id,
        literal("pending"),
        is_dnc_expr,
    ).where(*filters)

    # ON CONFLICT DO NOTHING against uq_campaign_recipient makes enrolment
    # race-safe AND additive-idempotent; RETURNING gives reliable counts
    # (rowcount is driver-dependent for ON CONFLICT).
    inserted = db.execute(
        pg_insert(CampaignRecipient)
        .from_select(
            ["id", "organization_id", "campaign_id", "contact_id", "status", "is_dnc"],
            source_select,
        )
        .on_conflict_do_nothing(index_elements=["campaign_id", "contact_id"])
        .returning(CampaignRecipient.is_dnc)
    ).all()
    enrolled = len(inserted)
    flagged = sum(1 for (dnc,) in inserted if dnc)
    skipped = matched - enrolled

    campaign.audience_filter = {
        **(campaign.audience_filter or {}),
        "last_enrolment": {
            "lifecycle_stage": payload.lifecycle_stage,
            "source": payload.source,
            "tag_ids": [str(t) for t in payload.tag_ids],
            "matched": matched,
            "enrolled": enrolled,
            "at": datetime.now(UTC).isoformat(),
        },
    }
    db.commit()
    return AudienceResult(
        matched=matched,
        enrolled=enrolled,
        skipped_already_enrolled=skipped,
        flagged_dnc=flagged,
    )


# ── Analytics ────────────────────────────────────────────────────────────────


class DispositionCount(BaseModel):
    code: str
    count: int


class CampaignAnalytics(BaseModel):
    # Recipient funnel (all campaign types)
    total_recipients: int
    pending: int
    sent: int
    delivered: int
    failed: int
    dialling: int
    exhausted: int
    # Engagement — distinct campaign contacts with an inbound message after
    # the campaign went out. An approximation (any inbound counts, not only
    # direct replies) and labeled as such in the UI.
    replies: int
    reply_rate: float | None
    # Voice campaigns
    calls_attempted: int
    calls_connected: int
    connect_rate: float | None
    total_talk_seconds: int
    dispositions: list[DispositionCount]


@router.get("/{campaign_id}/analytics", response_model=CampaignAnalytics)
def campaign_analytics(
    campaign_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> CampaignAnalytics:
    """Per-campaign outcome funnel — supervisor+ (same guard as campaign CRUD)."""
    _, membership = auth
    organization_id = membership.organization_id
    campaign = db.scalar(
        select(Campaign).where(
            Campaign.id == campaign_id,
            Campaign.organization_id == organization_id,
        )
    )
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")

    status_counts = dict(
        db.execute(
            select(CampaignRecipient.status, func.count())
            .where(CampaignRecipient.campaign_id == campaign.id)
            .group_by(CampaignRecipient.status)
        ).all()
    )
    total = sum(status_counts.values())

    # Replies: distinct campaign contacts with any inbound message after send.
    replies = 0
    if campaign.sent_at is not None:
        from app.models.messaging import Message

        campaign_contacts = select(CampaignRecipient.contact_id).where(
            CampaignRecipient.campaign_id == campaign.id
        )
        replies = (
            db.scalar(
                select(func.count(func.distinct(Message.contact_id))).where(
                    Message.organization_id == organization_id,
                    Message.direction == "inbound",
                    Message.created_at >= campaign.sent_at,
                    Message.contact_id.in_(campaign_contacts),
                )
            )
            or 0
        )
    reached = status_counts.get("sent", 0) + status_counts.get("delivered", 0)
    reply_rate = round(replies / reached, 4) if reached else None

    # Voice outcomes via CampaignCall → Call.
    from app.models.calls import Call

    calls_attempted = (
        db.scalar(select(func.count()).where(CampaignCall.campaign_id == campaign.id)) or 0
    )
    calls_connected = (
        db.scalar(
            select(func.count())
            .select_from(CampaignCall)
            .join(Call, Call.id == CampaignCall.call_id)
            .where(
                CampaignCall.campaign_id == campaign.id,
                Call.status == "completed",
            )
        )
        or 0
    )
    talk_seconds = (
        db.scalar(
            select(func.coalesce(func.sum(Call.duration_seconds), 0))
            .select_from(CampaignCall)
            .join(Call, Call.id == CampaignCall.call_id)
            .where(CampaignCall.campaign_id == campaign.id)
        )
        or 0
    )
    dispositions = [
        DispositionCount(code=code, count=n)
        for code, n in db.execute(
            select(CampaignCall.disposition_code, func.count())
            .where(
                CampaignCall.campaign_id == campaign.id,
                CampaignCall.disposition_code.isnot(None),
            )
            .group_by(CampaignCall.disposition_code)
            .order_by(func.count().desc())
        ).all()
    ]

    return CampaignAnalytics(
        total_recipients=total,
        pending=status_counts.get("pending", 0),
        sent=status_counts.get("sent", 0),
        delivered=status_counts.get("delivered", 0),
        failed=status_counts.get("failed", 0),
        dialling=status_counts.get("dialling", 0),
        exhausted=status_counts.get("exhausted", 0),
        replies=replies,
        reply_rate=reply_rate,
        calls_attempted=calls_attempted,
        calls_connected=calls_connected,
        connect_rate=round(calls_connected / calls_attempted, 4) if calls_attempted else None,
        total_talk_seconds=int(talk_seconds),
        dispositions=dispositions,
    )
