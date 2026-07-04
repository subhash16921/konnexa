"""add_created_by_platform_user_id_to_organizations

Revision ID: 7846529bfd0b
Revises: 202607030002
Create Date: 2026-07-04 02:51:57.061562

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7846529bfd0b"
down_revision: str | None = "202607030002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("created_by_platform_user_id", sa.UUID(), nullable=True),
    )
    op.create_index(
        op.f("ix_organizations_created_by_platform_user_id"),
        "organizations",
        ["created_by_platform_user_id"],
        unique=False,
    )
    op.create_foreign_key(
        op.f("fk_organizations_created_by_platform_user_id_platform_users"),
        "organizations",
        "platform_users",
        ["created_by_platform_user_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_organizations_created_by_platform_user_id_platform_users"),
        "organizations",
        type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_organizations_created_by_platform_user_id"),
        table_name="organizations",
    )
    op.drop_column("organizations", "created_by_platform_user_id")
