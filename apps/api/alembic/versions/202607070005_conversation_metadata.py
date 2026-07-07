"""conversations.metadata JSONB (Story 3.4) + deliveries pattern index (3.3).

The referral payload from click-to-WhatsApp ads is persisted on both the
Contact (existing metadata column) and the Conversation (this new column),
per FR-11. Additive with a server default; no RLS change (table already
covered by 202606290001).

Also adds a varchar_pattern_ops index on webhook_events.provider_event_id:
the lead-webhook deliveries endpoint filters by `LIKE '{config_id}:%'`,
which the unique btree can't serve under a non-C collation — without this,
every deliveries view sequential-scans the shared webhook_events table.

Revision ID: 202607070005
Revises: 202607070004
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202607070005"
down_revision: str | None = "202607070004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.execute(
        "CREATE INDEX ix_webhook_events_provider_event_id_pattern "
        "ON webhook_events (provider_event_id varchar_pattern_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_webhook_events_provider_event_id_pattern")
    op.drop_column("conversations", "metadata")
