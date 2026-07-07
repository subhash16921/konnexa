"""Indexes for the per-org usage aggregation queries (Story 1.5, AD-9).

The usage rollup filters messages and calls by (organization_id, created_at).
messages had no organization_id index at all — every cache miss was a full
scan of the platform's highest-volume table; calls only had (org, started_at).
"""

from __future__ import annotations

from alembic import op

revision: str = "202607070002"
down_revision: str | None = "202607070001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_messages_org_created", "messages", ["organization_id", "created_at"])
    op.create_index("ix_calls_org_created", "calls", ["organization_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_calls_org_created", table_name="calls")
    op.drop_index("ix_messages_org_created", table_name="messages")
