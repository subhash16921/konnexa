"""membership_availability_reason

Revision ID: 202606270001
Revises: 202606230001
Create Date: 2026-06-27

Add memberships.availability_reason — the Not-Ready reason / AUX code an agent
selects when going to a not-ready state (e.g. lunch, meeting, training).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "202606270001"
down_revision: str | None = "202606230001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "memberships",
        sa.Column("availability_reason", sa.String(length=40), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("memberships", "availability_reason")
