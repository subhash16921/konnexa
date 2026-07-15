"""After-hours auto-reply settings on organizations (product quick-wins, ID-37).

Tenant-configurable WhatsApp auto-reply for inbound messages outside business
hours: an enabled flag, a window in minutes-of-day interpreted in the org's
timezone, working days as ISO weekday digits (Mon=1 … Sun=7), and the reply
text. Server defaults make the feature strictly opt-in for existing orgs.

Revision ID: 202607150001
Revises: 202607070006
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "202607150001"
down_revision: str | None = "202607070006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("auto_reply_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "organizations",
        sa.Column("business_hours_start", sa.Integer(), nullable=False, server_default="540"),
    )
    op.add_column(
        "organizations",
        sa.Column("business_hours_end", sa.Integer(), nullable=False, server_default="1140"),
    )
    op.add_column(
        "organizations",
        sa.Column("business_days", sa.String(length=14), nullable=False, server_default="123456"),
    )
    op.add_column(
        "organizations",
        sa.Column("auto_reply_message", sa.String(length=1000), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("organizations", "auto_reply_message")
    op.drop_column("organizations", "business_days")
    op.drop_column("organizations", "business_hours_end")
    op.drop_column("organizations", "business_hours_start")
    op.drop_column("organizations", "auto_reply_enabled")
