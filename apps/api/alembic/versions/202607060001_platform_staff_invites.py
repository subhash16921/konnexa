"""platform staff invites — nullable staff passwords, staff tokens, twilio error

- platform_users.password_hash becomes nullable: staff created via invite link
  have no password until they set one (mirrors the customer owner-invite flow)
- new platform_password_tokens table (sha256-hashed single-use tokens for
  staff invites + staff password resets)
- organizations.twilio_last_error: last provisioning failure message so ops
  can diagnose + retry from the platform admin UI

Revision ID: 202607060001
Revises: 202607050002
Create Date: 2026-07-06

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "202607060001"
down_revision: str | None = "202607050002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "platform_users", "password_hash", existing_type=sa.String(length=256), nullable=True
    )
    op.add_column(
        "organizations", sa.Column("twilio_last_error", sa.String(length=500), nullable=True)
    )
    op.create_table(
        "platform_password_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("platform_user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=30), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "purpose IN ('staff_invite', 'password_reset')",
            name=op.f("ck_platform_password_tokens_purpose"),
        ),
        sa.ForeignKeyConstraint(
            ["platform_user_id"],
            ["platform_users.id"],
            name=op.f("fk_platform_password_tokens_platform_user_id_platform_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_password_tokens")),
    )
    op.create_index(
        op.f("ix_platform_password_tokens_platform_user_id"),
        "platform_password_tokens",
        ["platform_user_id"],
    )
    op.create_index(
        op.f("ix_platform_password_tokens_token_hash"),
        "platform_password_tokens",
        ["token_hash"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_platform_password_tokens_token_hash"), table_name="platform_password_tokens"
    )
    op.drop_index(
        op.f("ix_platform_password_tokens_platform_user_id"),
        table_name="platform_password_tokens",
    )
    op.drop_table("platform_password_tokens")
    op.drop_column("organizations", "twilio_last_error")
    op.alter_column(
        "platform_users", "password_hash", existing_type=sa.String(length=256), nullable=False
    )
