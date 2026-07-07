"""Create lead_webhooks — per-org lead webhook configs (Story 3.1, AD-7).

One row per named webhook config. The raw bearer token is shown exactly once
at creation; only its sha256 hex lands in token_hash (invites/password_tokens
precedent). field_mapping / automation are opaque JSONB — automation is stored
now but only executed from Story 3.2.

RLS uses the channel_accounts split-policy precedent (202606290003), NOT the
plain FOR ALL policy: `POST /v1/leads/inbound` resolves the config by token
hash BEFORE any tenant context exists, so SELECT must work without a tenant
GUC (open only when no context is set; org-scoped otherwise). Writes stay
tenant-scoped.

Revision ID: 202607070004
Revises: 202607070003
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202607070004"
down_revision: str | None = "202607070003"
branch_labels = None
depends_on = None

_TABLE = "lead_webhooks"
_EXPR = "organization_id = NULLIF(current_setting('app.organization_id', TRUE), '')::uuid"


def upgrade() -> None:
    op.create_table(
        _TABLE,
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
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "field_mapping",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "automation",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("last_delivery_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_delivery_status", sa.String(length=40), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("token_hash", name="uq_lead_webhooks_token_hash"),
        sa.UniqueConstraint("organization_id", "name", name="uq_lead_webhooks_org_name"),
    )
    op.create_index("ix_lead_webhooks_organization_id", _TABLE, ["organization_id"])

    op.execute(f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY")
    # SELECT: own-org rows, OR any row when no tenant context is set — the
    # inbound endpoint resolves configs by token hash before an org is known.
    # Narrower than USING (true): sessions carrying a tenant GUC can never
    # read another org's configs (review finding).
    op.execute(
        f"CREATE POLICY {_TABLE}_select ON {_TABLE} FOR SELECT USING "
        f"({_EXPR} OR NULLIF(current_setting('app.organization_id', TRUE), '') IS NULL)"
    )
    op.execute(f"CREATE POLICY {_TABLE}_insert ON {_TABLE} FOR INSERT WITH CHECK ({_EXPR})")
    op.execute(
        f"CREATE POLICY {_TABLE}_update ON {_TABLE} FOR UPDATE USING ({_EXPR}) WITH CHECK ({_EXPR})"
    )
    op.execute(f"CREATE POLICY {_TABLE}_delete ON {_TABLE} FOR DELETE USING ({_EXPR})")


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_select ON {_TABLE}")
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_insert ON {_TABLE}")
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_update ON {_TABLE}")
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_delete ON {_TABLE}")
    op.drop_index("ix_lead_webhooks_organization_id", table_name=_TABLE)
    op.drop_table(_TABLE)
