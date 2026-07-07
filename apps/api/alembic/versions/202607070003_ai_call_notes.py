"""AI call notes pipeline tables: call_ai_notes + ai_usage (Story 2.2, AD-4/AD-6).

Both tables are tenant-scoped and get the standard RLS policy
(ENABLE + FORCE + single USING/WITH CHECK policy, per 202606290001).

Revision ID: 202607070003
Revises: 202607070002
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision: str = "202607070003"
down_revision: str | None = "202607070002"
branch_labels = None
depends_on = None

_POLICY_EXPR = "organization_id = NULLIF(current_setting('app.organization_id', TRUE), '')::uuid"
_RLS_TABLES = ["call_ai_notes", "ai_usage"]


def upgrade() -> None:
    op.create_table(
        "call_ai_notes",
        sa.Column("call_id", UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("suggested_disposition", sa.String(length=40), nullable=True),
        sa.Column("task_draft", JSONB(), nullable=True),
        sa.Column("language", sa.String(length=20), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("status IN ('pending', 'completed', 'failed')", name="status"),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("call_id"),
    )
    op.create_table(
        "ai_usage",
        sa.Column("id", UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", UUID(as_uuid=True), nullable=False),
        sa.Column("call_id", UUID(as_uuid=True), nullable=False),
        sa.Column("stt_seconds", sa.Numeric(10, 2), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_estimate", sa.Numeric(10, 2), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_usage_org_created", "ai_usage", ["organization_id", "created_at"])

    for table in _RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_rls ON {table} "
            f"USING ({_POLICY_EXPR}) "
            f"WITH CHECK ({_POLICY_EXPR})"
        )


def downgrade() -> None:
    for table in reversed(_RLS_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_rls ON {table}")
    op.drop_index("ix_ai_usage_org_created", table_name="ai_usage")
    op.drop_table("ai_usage")
    op.drop_table("call_ai_notes")
