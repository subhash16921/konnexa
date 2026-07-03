"""reliability_indexes

Revision ID: 202606280001
Revises: 202606270001
Create Date: 2026-06-28

Add missing organization_id index on calls for the list-by-org endpoint.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "202606280001"
down_revision: str | None = "202606270001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_calls_org_started", "calls", ["organization_id", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_calls_org_started", table_name="calls")
