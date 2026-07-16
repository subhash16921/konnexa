from __future__ import annotations

import uuid
from datetime import datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Template(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "templates"
    __table_args__ = (
        Index("ix_templates_org_kind", "organization_id", "kind"),
        CheckConstraint(
            "channel_type IN ('voice', 'sms', 'whatsapp')",
            name="channel_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'approved', 'rejected')",
            name="status",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(String(60), nullable=False)
    channel_type: Mapped[str] = mapped_column(String(40), nullable=False, default="whatsapp")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    provider_template_name: Mapped[str | None] = mapped_column(String(180))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    variables: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="draft")
    # DLT registration metadata (Story 4.1) — recorded from the external
    # portal; activation of SMS campaigns is gated on dlt_template_id (AD-8).
    dlt_template_id: Mapped[str | None] = mapped_column(String(40))
    dlt_header: Mapped[str | None] = mapped_column(String(40))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Campaign(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        Index("ix_campaigns_org_status", "organization_id", "status"),
        CheckConstraint(
            "campaign_type IN ('whatsapp', 'sms', 'voice')",
            name="campaign_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'scheduled', 'active', 'paused', 'completed', 'cancelled',"
            " 'archived')",
            name="status",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("templates.id")
    )
    channel_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channel_accounts.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    campaign_type: Mapped[str] = mapped_column(String(20), nullable=False, default="whatsapp")
    audience_filter: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="draft")
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Voice campaign fields
    calling_hours_start: Mapped[time | None] = mapped_column(Time, nullable=True)
    calling_hours_end: Mapped[time | None] = mapped_column(Time, nullable=True)
    campaign_timezone: Mapped[str | None] = mapped_column(String(80), nullable=True)
    max_daily_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    acw_timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    amd_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    voicemail_recording_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CampaignRecipient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaign_recipients"
    __table_args__ = (
        Index("ix_campaign_recipients_campaign_status", "campaign_id", "status"),
        Index("ix_campaign_recipients_contact_id", "contact_id"),
        # Delivery callbacks resolve recipients by their message row.
        Index("ix_campaign_recipients_message_id", "message_id"),
        # One enrolment per contact per campaign — races on audience-enrol and
        # ON CONFLICT DO NOTHING both rely on this.
        UniqueConstraint("campaign_id", "contact_id", name="uq_campaign_recipient"),
        CheckConstraint(
            "status IN ('pending', 'sent', 'delivered', 'failed', 'dialling', 'exhausted')",
            name="status",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id")
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    # Voice dialler fields
    daily_attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_dnc: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
