"""voice_schema_calls_channel_updates

Revision ID: 7b65bd68ee56
Revises: dea4b6b96682
Create Date: 2026-06-15 19:16:34.231052

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '7b65bd68ee56'
down_revision: Union[str, None] = 'dea4b6b96682'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # All columns in this migration were already included in 202605230001.
    # This migration is a no-op when running from a clean state.
    pass


def downgrade() -> None:
    pass
