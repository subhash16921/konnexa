from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class CallAINote(TimestampMixin, Base):
    """AI-generated wrap-up for one call (architecture AD-4/AD-6).

    call_id is the primary key — the schema itself enforces "exactly one row
    per call". The pipeline worker is the only writer; ACW reads it via
    GET /v1/calls/{id}/ai-notes and the confirm action writes Tasks and
    dispositions through the existing manual endpoints, never this table.
    """

    __tablename__ = "call_ai_notes"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'completed', 'failed')", name="status"),
    )

    call_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    summary: Mapped[str | None] = mapped_column(Text)
    suggested_disposition: Mapped[str | None] = mapped_column(String(40))
    task_draft: Mapped[dict | None] = mapped_column(JSONB)
    language: Mapped[str | None] = mapped_column(String(20))
    latency_ms: Mapped[int | None] = mapped_column(Integer)


class AIUsage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One row per pipeline run (AD-6) — spend accountability, success or failure.

    Token/second counts are stored raw; cost_estimate is INR at 2dp (metering
    estimate, not billing truth). Story 2.4 aggregates this per org/month.
    """

    __tablename__ = "ai_usage"
    __table_args__ = (
        # 2.4's monthly aggregation reads (org, created_at) — the 1.5 review's
        # HIGH finding was exactly this index missing on messages/calls.
        Index("ix_ai_usage_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    call_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calls.id", ondelete="CASCADE"), nullable=False
    )
    stt_seconds: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_estimate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
