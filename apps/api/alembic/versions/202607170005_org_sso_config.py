"""Per-org OIDC single sign-on config (opt-in).

Revision ID: 202607170005
Revises: 202607170004
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "202607170005"
down_revision: str | None = "202607170004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "org_sso_configs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "organization_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(40), nullable=False, server_default="oidc"),
        sa.Column("email_domain", sa.String(180), nullable=False),
        sa.Column("discovery_url", sa.String(500), nullable=False),
        sa.Column("client_id", sa.String(200), nullable=False),
        sa.Column("client_secret", sa.String(500), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("enforced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verification_token", sa.String(80), nullable=False),
        sa.Column("domain_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("organization_id", name="uq_sso_org"),
        sa.UniqueConstraint("email_domain", name="uq_sso_domain"),
    )


def downgrade() -> None:
    op.drop_table("org_sso_configs")
