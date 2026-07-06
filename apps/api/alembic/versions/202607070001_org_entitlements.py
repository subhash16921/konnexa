"""Create org_entitlements — per-org Service grants (Story 1.1, AD-2).

One row per (org, service) grant; absence of a row means not granted.
RLS enabled + forced with the standard org-isolation policy so tenant
requests only ever see their own grants; contexts without an org id
(workers before auth) see zero rows, which the service layer treats as
deny (fail-closed).

Revision ID: 202607070001
Revises: 202607060002
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202607070001"
down_revision: str | None = "202607060002"
branch_labels = None
depends_on = None

_POLICY_EXPR = "organization_id = NULLIF(current_setting('app.organization_id', TRUE), '')::uuid"

_SERVICES = (
    "'voice:inbound', 'voice:outbound', 'sms:inbound', 'sms:outbound',"
    " 'whatsapp:inbound', 'whatsapp:outbound', 'ai_assist'"
)


def upgrade() -> None:
    op.create_table(
        "org_entitlements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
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

    op.execute("ALTER TABLE org_entitlements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE org_entitlements FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY org_entitlements_rls ON org_entitlements "
        f"USING ({_POLICY_EXPR}) "
        f"WITH CHECK ({_POLICY_EXPR})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS org_entitlements_rls ON org_entitlements")
    op.drop_index("ix_org_entitlements_organization_id", table_name="org_entitlements")
    op.drop_table("org_entitlements")
