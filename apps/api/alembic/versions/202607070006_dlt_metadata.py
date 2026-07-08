"""DLT metadata — templates + organizations (Story 4.1, FR-12, AD-8).

India's DLT regime requires a registered template id (and optionally a
header/sender id) per SMS template, and an entity id per organisation.
All three are nullable strings: registration happens in external portals
and is recorded here; enforcement is activation-time only (services/dlt.py).

Revision ID: 202607070006
Revises: 202607070005
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "202607070006"
down_revision: str | None = "202607070005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("templates", sa.Column("dlt_template_id", sa.String(length=40), nullable=True))
    op.add_column("templates", sa.Column("dlt_header", sa.String(length=40), nullable=True))
    op.add_column("organizations", sa.Column("dlt_entity_id", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("organizations", "dlt_entity_id")
    op.drop_column("templates", "dlt_header")
    op.drop_column("templates", "dlt_template_id")
