"""hash member-invite tokens — last raw-token surface in the database

invites.token (raw uuid) becomes invites.token_hash (sha256 hex), matching the
password_tokens / platform_password_tokens pattern. Existing pending links carry
the uuid string as the token, so backfilling token_hash = sha256(token::text)
keeps every outstanding invite link working.

Revision ID: 202607060002
Revises: 202607060001
Create Date: 2026-07-06

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "202607060002"
down_revision: str | None = "202607060001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("invites", sa.Column("token_hash", sa.String(length=64), nullable=True))
    op.execute(
        "UPDATE invites SET token_hash = encode(sha256(convert_to(token::text, 'UTF8')), 'hex')"
    )
    op.alter_column("invites", "token_hash", existing_type=sa.String(length=64), nullable=False)
    op.create_index(op.f("ix_invites_token_hash"), "invites", ["token_hash"], unique=True)
    op.drop_column("invites", "token")


def downgrade() -> None:
    # Raw tokens are unrecoverable from hashes; restore the column with fresh
    # random uuids (outstanding links break — acceptable for a downgrade).
    op.add_column(
        "invites",
        sa.Column("token", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
    )
    op.alter_column("invites", "token", server_default=None)
    op.create_index(op.f("ix_invites_token"), "invites", ["token"], unique=True)
    op.drop_index(op.f("ix_invites_token_hash"), table_name="invites")
    op.drop_column("invites", "token_hash")
