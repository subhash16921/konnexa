from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class LeadWebhook(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "lead_webhooks"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_lead_webhooks_token_hash"),
        UniqueConstraint("organization_id", "name", name="uq_lead_webhooks_org_name"),
        Index("ix_lead_webhooks_organization_id", "organization_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # sha256 hex of the bearer token; the raw value is returned once at creation.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    field_mapping: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Stored from creation for schema stability; executed from Story 3.2.
    automation: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    last_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_delivery_status: Mapped[str | None] = mapped_column(String(40))
