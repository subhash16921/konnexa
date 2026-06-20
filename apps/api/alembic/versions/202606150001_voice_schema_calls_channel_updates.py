"""voice_schema_calls_channel_updates

Revision ID: 7b65bd68ee56
Revises: dea4b6b96682
Create Date: 2026-06-15 19:16:34.231052

"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "7b65bd68ee56"
down_revision: str | None = "dea4b6b96682"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # All columns in this migration were already included in 202605230001.
    # This migration is a no-op when running from a clean state.
    pass


def downgrade() -> None:
    pass
