from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Call(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "calls"
    __table_args__ = (
        Index("ix_calls_contact_started", "contact_id", "started_at"),
        Index("ix_calls_org_started", "organization_id", "started_at"),
        Index("ix_calls_org_created", "organization_id", "created_at"),
        CheckConstraint("direction IN ('inbound', 'outbound')", name="direction"),
        CheckConstraint("call_type IN ('pstn', 'webrtc')", name="call_type"),
        CheckConstraint(
            "status IN ('queued', 'initiated', 'ringing', 'in-progress', 'completed',"
            " 'busy', 'no-answer', 'failed', 'canceled')",
            name="status",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contacts.id")
    )
    channel_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("channel_accounts.id")
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id")
    )
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    call_type: Mapped[str] = mapped_column(String(20), nullable=False, default="pstn")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="initiated")
    from_number: Mapped[str | None] = mapped_column(String(40))
    to_number: Mapped[str | None] = mapped_column(String(40))
    twilio_call_sid: Mapped[str | None] = mapped_column(String(80), unique=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    recording_url: Mapped[str | None] = mapped_column(Text)
    recording_sid: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Power dialler fields
    agent_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    conference_sid: Mapped[str | None] = mapped_column(String(80), nullable=True)
    disposition: Mapped[str | None] = mapped_column(String(40), nullable=True)

    @property
    def notes(self) -> str | None:
        """After-Call Work wrap-up notes (stored in payload)."""
        return (self.payload or {}).get("acw_notes")

    @property
    def contact_name(self) -> str | None:
        """Resolved contact display name (set transiently by the list endpoint)."""
        return getattr(self, "_contact_name", None)

    @property
    def ai_summary(self) -> str | None:
        """Completed AI note summary (set transiently by the list endpoint)."""
        return getattr(self, "_ai_summary", None)
