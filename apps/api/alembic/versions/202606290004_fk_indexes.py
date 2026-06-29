"""Add missing organization_id indexes on FK columns for RLS query performance.

Tables notes, assignments, campaign_sessions, campaign_calls, webhook_events, and
audit_logs all have organization_id foreign keys without a supporting btree index.
RLS policies evaluate WHERE organization_id = ? on every row access; without an index
PostgreSQL falls back to a seq-scan of the entire table under each tenant.

Revision ID: 202606290004
Revises: 202606290003
Create Date: 2026-06-29
"""

from alembic import op

revision: str = "202606290004"
down_revision: str | None = "202606290003"
branch_labels = None
depends_on = None

_INDEXES = [
    ("notes", "ix_notes_organization_id", ["organization_id"]),
    ("assignments", "ix_assignments_organization_id", ["organization_id"]),
    ("campaign_sessions", "ix_campaign_sessions_organization_id", ["organization_id"]),
    ("campaign_calls", "ix_campaign_calls_organization_id", ["organization_id"]),
    ("webhook_events", "ix_webhook_events_organization_id", ["organization_id"]),
    ("audit_logs", "ix_audit_logs_organization_id", ["organization_id"]),
]


def upgrade() -> None:
    for table, index_name, columns in _INDEXES:
        op.create_index(index_name, table, columns)


def downgrade() -> None:
    for table, index_name, _columns in reversed(_INDEXES):
        op.drop_index(index_name, table_name=table)
