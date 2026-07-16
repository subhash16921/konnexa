"""Per-org recording retention + custom lifecycle stages.

recording_retention_days: NULL = platform default (settings, currently 365).
lifecycle_stages: NULL = platform default list (lead/prospect/customer/
inactive); orgs may define their own pipeline vocabulary.

Revision ID: 202607160001
Revises: 202607150001
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "202607160001"
down_revision: str | None = "202607150001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("recording_retention_days", sa.Integer(), nullable=True),
    )
    op.add_column(
        "organizations",
        sa.Column("lifecycle_stages", JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("organizations", "lifecycle_stages")
    op.drop_column("organizations", "recording_retention_days")
