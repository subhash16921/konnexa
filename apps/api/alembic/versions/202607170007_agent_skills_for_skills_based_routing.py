"""Agent skills for skills-based routing.

Revision ID: 202607170007
Revises: 202607170006
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "202607170007"
down_revision: str | None = "202607170006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "member_skills",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", UUID(as_uuid=True), nullable=False),
        sa.Column("membership_id", UUID(as_uuid=True), nullable=False),
        sa.Column("skill", sa.String(length=40), nullable=False),
        sa.ForeignKeyConstraint(
            ["membership_id"],
            ["memberships.id"],
            name=op.f("fk_member_skills_membership_id_memberships"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_member_skills_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_member_skills")),
        sa.UniqueConstraint("membership_id", "skill", name="uq_member_skill"),
    )
    op.create_index(
        "ix_member_skills_org_skill", "member_skills", ["organization_id", "skill"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_member_skills_org_skill", table_name="member_skills")
    op.drop_table("member_skills")
