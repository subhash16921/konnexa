"""Org team-access policy: inbox_visibility + agents_claim_unassigned.

Revision ID: 202607160005
Revises: 202607160003
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "202607160005"
down_revision: str | None = "202607160003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("inbox_visibility", sa.String(20), nullable=False, server_default="shared"),
    )
    op.add_column(
        "organizations",
        sa.Column(
            "agents_claim_unassigned", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )


def downgrade() -> None:
    op.drop_column("organizations", "agents_claim_unassigned")
    op.drop_column("organizations", "inbox_visibility")
