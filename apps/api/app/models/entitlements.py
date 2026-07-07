from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class OrgEntitlement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single Service grant for an Org — absence of a row means not granted.

    Service ids are `channel:direction` pairs plus the `ai_assist` add-on;
    the canonical list lives in app.services.entitlements.SERVICES and must
    stay in sync with this model's CHECK constraint and the table migration.
    The only reader is app.services.entitlements.check_entitlement (AD-2);
    never query this table directly from routes.

    No RLS on this table (memberships/invites precedent): it is written
    pre-auth at registration and read without a tenant GUC by the platform
    console and workers; the single reader always filters by organization_id.
    """

    __tablename__ = "org_entitlements"
    __table_args__ = (
        UniqueConstraint("organization_id", "service", name="uq_org_entitlements_org_service"),
        Index("ix_org_entitlements_organization_id", "organization_id"),
        CheckConstraint(
            "service IN ('voice:inbound', 'voice:outbound', 'sms:inbound', 'sms:outbound',"
            " 'whatsapp:inbound', 'whatsapp:outbound', 'ai_assist')",
            name="service",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    service: Mapped[str] = mapped_column(String(40), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Trial grants expire; paid grants have expires_at NULL (never expire).
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
