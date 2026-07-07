"""Create org_entitlements — per-org Service grants (Story 1.1, AD-2).

One row per (org, service) grant; absence of a row means not granted.

Deliberately NO row-level security, following the memberships/invites
precedent from 202606290001: this table is written pre-auth (self-serve
registration grants the trial before any JWT exists), read by contexts
without a tenant GUC (platform-admin console, workers), and its single
reader — app.services.entitlements.check_entitlement — always filters
explicitly by organization_id. RLS here would reject the registration
insert and poison the entitlement cache with context-dependent reads
(verified empirically in code review, 2026-07-07).

Revision ID: 202607070001
Revises: 202607060002
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202607070001"
down_revision: str | None = "202607060002"
branch_labels = None
depends_on = None

_SERVICES = (
    "'voice:inbound', 'voice:outbound', 'sms:inbound', 'sms:outbound',"
    " 'whatsapp:inbound', 'whatsapp:outbound', 'ai_assist'"
)


def upgrade() -> None:
    op.create_table(
        "org_entitlements",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("service", sa.String(length=40), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("organization_id", "service", name="uq_org_entitlements_org_service"),
        sa.CheckConstraint(f"service IN ({_SERVICES})", name="service"),
    )
    op.create_index("ix_org_entitlements_organization_id", "org_entitlements", ["organization_id"])


def downgrade() -> None:
    op.drop_index("ix_org_entitlements_organization_id", table_name="org_entitlements")
    op.drop_table("org_entitlements")
