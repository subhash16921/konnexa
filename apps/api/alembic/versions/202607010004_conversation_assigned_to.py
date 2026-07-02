Global contact search """Add assigned_to_user_id to conversations for agent assignment

Revision ID: 202607010004
Revises: 202607010003
Create Date: 2026-07-01
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "202607010004"
down_revision = "202607010003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "assigned_to_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_conversations_assigned_to",
        "conversations",
        ["assigned_to_user_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_conversations_assigned_to", table_name="conversations")
    op.drop_column("conversations", "assigned_to_user_id")
