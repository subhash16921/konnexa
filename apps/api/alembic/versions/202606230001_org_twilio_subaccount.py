"""org_twilio_subaccount

Revision ID: 202606230001
Revises: 202606160002
Create Date: 2026-06-23

Add per-org Twilio subaccount fields to organizations: twilio_subaccount_sid
(the Twilio subaccount SID — the auth_token lives in Key Vault, never the DB)
and twilio_status (provisioning state: unprovisioned | active | failed).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "202606230001"
down_revision: str | None = "202606160002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("twilio_subaccount_sid", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "organizations",
        sa.Column(
            "twilio_status",
            sa.String(length=40),
            nullable=False,
            server_default="unprovisioned",
        ),
    )
    op.create_index(
        "ix_organizations_twilio_subaccount_sid",
        "organizations",
        ["twilio_subaccount_sid"],
    )


def downgrade() -> None:
    op.drop_index("ix_organizations_twilio_subaccount_sid", table_name="organizations")
    op.drop_column("organizations", "twilio_status")
    op.drop_column("organizations", "twilio_subaccount_sid")
