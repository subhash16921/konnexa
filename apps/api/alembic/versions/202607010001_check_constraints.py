"""Add CHECK constraints for messages.message_type and webhook_events.status

Revision ID: 202607010001
Revises: 202606290004
Create Date: 2026-07-01
"""

from __future__ import annotations

from alembic import op

revision = "202607010001"
down_revision = "202606290004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE messages ADD CONSTRAINT ck_messages_message_type"
        " CHECK (message_type IN ('text', 'template', 'image', 'audio', 'video', 'document'))"
    )
    op.execute(
        "ALTER TABLE webhook_events ADD CONSTRAINT ck_webhook_events_status"
        " CHECK (status IN ('received', 'processed', 'failed'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE messages DROP CONSTRAINT IF EXISTS ck_messages_message_type")
    op.execute("ALTER TABLE webhook_events DROP CONSTRAINT IF EXISTS ck_webhook_events_status")
