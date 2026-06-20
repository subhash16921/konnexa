"""list_query_indexes

Revision ID: 202606160002
Revises: 202606160001
Create Date: 2026-06-16

Add composite indexes on organization_id for the three tables whose list
endpoints were doing full table scans: contacts, conversations, tasks.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "202606160002"
down_revision: str | None = "202606160001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_contacts_org_updated",
        "contacts",
        ["organization_id", "updated_at"],
    )
    op.create_index(
        "ix_conversations_org_last_msg",
        "conversations",
        ["organization_id", "last_message_at"],
    )
    op.create_index(
        "ix_tasks_org_due",
        "tasks",
        ["organization_id", "due_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_tasks_org_due", table_name="tasks")
    op.drop_index("ix_conversations_org_last_msg", table_name="conversations")
    op.drop_index("ix_contacts_org_updated", table_name="contacts")
