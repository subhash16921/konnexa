"""Unique (campaign_id, contact_id) on campaign_recipients.

Prevents duplicate enrolment (audience-filter race / double-click) and backs
the ON CONFLICT DO NOTHING enrolment path. Any pre-existing duplicates are
collapsed to the earliest row before the constraint is added.

Revision ID: 202607160002
Revises: 202607160001
"""

from __future__ import annotations

from alembic import op

revision: str = "202607160002"
down_revision: str | None = "202607160001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Collapse any existing duplicates (keep the earliest created row) so the
    # constraint can be created on live data.
    op.execute(
        """
        DELETE FROM campaign_recipients a
        USING campaign_recipients b
        WHERE a.campaign_id = b.campaign_id
          AND a.contact_id = b.contact_id
          AND a.created_at > b.created_at
        """
    )
    op.create_unique_constraint(
        "uq_campaign_recipient", "campaign_recipients", ["campaign_id", "contact_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_campaign_recipient", "campaign_recipients", type_="unique")
