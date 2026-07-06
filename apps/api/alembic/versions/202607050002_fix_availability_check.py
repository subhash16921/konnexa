"""fix availability_status CHECK — allow the values the app actually uses

The 202606290002 hardening constraint allowed ('online', 'offline', 'break'),
but the API (VALID_AVAILABILITY), the softphone UI, and inbound call routing
all use 'available' and 'busy' — 'online' is used nowhere. Any agent setting
themselves available hit a CheckViolation (500) and inbound routing could
never find an available agent.

Revision ID: 202607050002
Revises: 202607050001
Create Date: 2026-07-05

"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "202607050002"
down_revision: str | None = "202607050001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Raw SQL: op.drop_constraint applies the metadata naming convention
# inconsistently across alembic versions/environments (doubling the ck_ prefix
# on fresh databases), so drop every name the constraint has ever had.
_DROP = """
ALTER TABLE memberships DROP CONSTRAINT IF EXISTS ck_memberships_availability_status;
ALTER TABLE memberships DROP CONSTRAINT IF EXISTS ck_memberships_ck_memberships_availability_status;
"""


def upgrade() -> None:
    op.execute(_DROP)
    op.execute(
        "ALTER TABLE memberships ADD CONSTRAINT ck_memberships_availability_status "
        "CHECK (availability_status IN ('available', 'busy', 'break', 'offline'))"
    )


def downgrade() -> None:
    op.execute(_DROP)
    op.execute(
        "ALTER TABLE memberships ADD CONSTRAINT ck_memberships_availability_status "
        "CHECK (availability_status IN ('online', 'offline', 'break'))"
    )
