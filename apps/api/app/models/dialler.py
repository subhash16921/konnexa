from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DispositionCode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "disposition_codes"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_disposition_codes_org_code"),
        Index("ix_disposition_codes_organization_id", "organization_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    triggers_dnc: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    retry_after_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class DNCEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dnc_entries"
    __table_args__ = (
        UniqueConstraint("organization_id", "phone", name="uq_dnc_entries_org_phone"),
        Index("ix_dnc_entries_org_phone", "organization_id", "phone"),
        CheckConstraint(
            "source IN ('manual', 'csv_upload', 'agent_flag')",
            name="source",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    added_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="manual")
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)


class CampaignSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaign_sessions"
    __table_args__ = (
        Index("ix_campaign_sessions_organization_id", "organization_id"),
        Index("ix_campaign_sessions_campaign_status", "campaign_id", "status"),
        Index("ix_campaign_sessions_agent_status", "agent_user_id", "status"),
        # One active/paused dialler session per agent at a time (partial unique).
        Index(
            "uq_campaign_sessions_agent_active",
            "agent_user_id",
            unique=True,
            postgresql_where=text("status IN ('active', 'paused')"),
        ),
        CheckConstraint(
            "status IN ('active', 'paused', 'ended')",
            name="status",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    agent_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CampaignCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "campaign_calls"
    __table_args__ = (
        Index("ix_campaign_calls_organization_id", "organization_id"),
        Index("ix_campaign_calls_campaign_created", "campaign_id", "created_at"),
        Index("ix_campaign_calls_session_id", "session_id"),
        Index("ix_campaign_calls_call_id", "call_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaign_sessions.id", ondelete="CASCADE"), nullable=False
    )
    campaign_recipient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaign_recipients.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calls.id", ondelete="SET NULL"), nullable=True
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    disposition_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    disposition_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    acw_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acw_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    scheduled_callback_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
