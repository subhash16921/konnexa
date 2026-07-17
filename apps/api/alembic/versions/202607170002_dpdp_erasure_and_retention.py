"""DPDP: contact erasure tombstone + per-org message retention.

Revision ID: 202607170002
Revises: 202607170001
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "202607170002"
down_revision: str | None = "202607170001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contacts", sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("organizations", sa.Column("message_retention_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("organizations", "message_retention_days")
    op.drop_column("contacts", "erased_at")
