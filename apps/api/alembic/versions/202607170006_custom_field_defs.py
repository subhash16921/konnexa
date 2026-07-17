"""Admin-defined custom fields on contacts.

Revision ID: 202607170006
Revises: 202607170005
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision: str = "202607170006"
down_revision: str | None = "202607170005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "custom_field_defs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "organization_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("field_type", sa.String(20), nullable=False, server_default="text"),
        sa.Column("options", JSONB(), nullable=True),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("organization_id", "key", name="uq_custom_field_org_key"),
        sa.CheckConstraint(
            "field_type IN ('text', 'number', 'date', 'select', 'boolean')",
            name="ck_custom_field_type",
        ),
    )
    # No standalone org index: uq(organization_id, key) already provides an
    # org-prefix btree, and all lookups are org-scoped through it.


def downgrade() -> None:
    op.drop_table("custom_field_defs")
