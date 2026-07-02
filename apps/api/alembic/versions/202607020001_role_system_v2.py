"""Role system v2: expand roles, billing_access, soft-delete on conversations/templates/campaigns

Revision ID: 202607020001
Revises: 202607010004
Create Date: 2026-07-02
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "202607020001"
down_revision = "202607010004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── memberships ────────────────────────────────────────────────────────
    # p2_schema_hardening already created ck_memberships_role with ('owner','admin','staff').
    # Drop it and replace with the expanded set.
    op.execute("ALTER TABLE memberships DROP CONSTRAINT IF EXISTS ck_memberships_role")
    op.execute("ALTER TABLE memberships DROP CONSTRAINT IF EXISTS role")  # legacy fallback
    # Migrate legacy 'staff' rows to 'agent' BEFORE the new CHECK constraint is added
    op.execute("UPDATE memberships SET role = 'agent' WHERE role = 'staff'")
    op.execute(
        "ALTER TABLE memberships ADD CONSTRAINT ck_memberships_role"
        " CHECK (role IN ('owner', 'admin', 'supervisor', 'agent', 'viewer'))"
    )
    # Add billing_access flag (owner-only to grant)
    op.add_column(
        "memberships",
        sa.Column("billing_access", sa.Boolean(), nullable=False, server_default="false"),
    )
    # Owner always has billing_access
    op.execute("UPDATE memberships SET billing_access = true WHERE role = 'owner'")

    # ── invites ────────────────────────────────────────────────────────────
    # Same pattern: p2_schema_hardening created ck_invites_role with old values.
    op.execute("ALTER TABLE invites DROP CONSTRAINT IF EXISTS ck_invites_role")
    op.execute("ALTER TABLE invites DROP CONSTRAINT IF EXISTS role")  # legacy fallback
    # Migrate legacy 'staff' invite rows to 'agent' before the constraint is re-added
    op.execute("UPDATE invites SET role = 'agent' WHERE role = 'staff'")
    op.execute(
        "ALTER TABLE invites ADD CONSTRAINT ck_invites_role"
        " CHECK (role IN ('admin', 'supervisor', 'agent', 'viewer'))"
    )
    # Migrate legacy 'staff' invite rows to 'agent'
    op.execute("UPDATE invites SET role = 'agent' WHERE role = 'staff'")

    # ── conversations ──────────────────────────────────────────────────────
    op.add_column(
        "conversations",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── templates ──────────────────────────────────────────────────────────
    op.add_column(
        "templates",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── campaigns ──────────────────────────────────────────────────────────
    op.add_column(
        "campaigns",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("campaigns", "deleted_at")
    op.drop_column("templates", "deleted_at")
    op.drop_column("conversations", "deleted_at")

    op.execute("ALTER TABLE invites DROP CONSTRAINT IF EXISTS ck_invites_role")
    op.execute("UPDATE invites SET role = 'staff' WHERE role IN ('supervisor', 'agent', 'viewer')")
    op.execute(
        "ALTER TABLE invites ADD CONSTRAINT ck_invites_role"
        " CHECK (role IN ('owner', 'admin', 'staff'))"
    )

    op.drop_column("memberships", "billing_access")
    op.execute("ALTER TABLE memberships DROP CONSTRAINT IF EXISTS ck_memberships_role")
    op.execute(
        "UPDATE memberships SET role = 'staff' WHERE role IN ('supervisor', 'agent', 'viewer')"
    )
    op.execute(
        "ALTER TABLE memberships ADD CONSTRAINT ck_memberships_role"
        " CHECK (role IN ('owner', 'admin', 'staff'))"
    )
