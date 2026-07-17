"""MFA (TOTP) on users + org-level require_mfa enforcement.

Revision ID: 202607170001
Revises: 202607160005
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "202607170001"
down_revision: str | None = "202607160005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("users", sa.Column("totp_secret", sa.String(64), nullable=True))
    op.add_column("users", sa.Column("mfa_backup_codes", JSONB(), nullable=True))
    op.add_column(
        "organizations",
        sa.Column("require_mfa", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("organizations", "require_mfa")
    op.drop_column("users", "mfa_backup_codes")
    op.drop_column("users", "totp_secret")
    op.drop_column("users", "mfa_enabled")
