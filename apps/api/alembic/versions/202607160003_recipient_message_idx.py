"""Index campaign_recipients.message_id.

Twilio delivery callbacks resolve the recipient by its message row to flip
sent → delivered/failed; without the index every DLR is a sequential scan.

Revision ID: 202607160003
Revises: 202607160002
"""

from __future__ import annotations

from alembic import op

revision: str = "202607160003"
down_revision: str | None = "202607160002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_campaign_recipients_message_id", "campaign_recipients", ["message_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_campaign_recipients_message_id", table_name="campaign_recipients")
