"""Add approval_status to organizations

Revision ID: 202607030001
Revises: 202607020002
Create Date: 2026-07-03
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "202607030001"
down_revision = "202607020002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column(
            "approval_status",
            sa.String(20),
            nullable=False,
            server_default="pending",
        ),
    )
    op.create_check_constraint(
        "ck_organizations_approval_status",
        "organizations",
        "approval_status IN ('pending', 'approved', 'rejected')",
    )
    op.create_index(
        "ix_organizations_approval_status",
        "organizations",
        ["approval_status"],
    )


def downgrade() -> None:
    op.drop_index("ix_organizations_approval_status", table_name="organizations")
    op.drop_constraint("ck_organizations_approval_status", "organizations", type_="check")
    op.drop_column("organizations", "approval_status")
