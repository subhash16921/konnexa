"""Provision the API runtime identity as a non-admin Entra Postgres user.

Runs only in Azure deployments (skipped when AZURE_POSTGRES_HOST is not set).
The migration job authenticates as the pgadmin managed identity, which is the
Postgres Entra Admin — only the Entra Admin can call pgaadauth_create_principal.

Idempotent: checks pg_roles before creating, and GRANT/ALTER DEFAULT PRIVILEGES
are safe to re-run on an existing role.
"""

from __future__ import annotations

import os

import sqlalchemy as sa

from alembic import op

revision = "202607030002"
down_revision = "202607030001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not os.environ.get("AZURE_POSTGRES_HOST"):
        return  # local / test — no Entra identities to provision

    app_identity = os.environ.get("AZURE_APP_IDENTITY_NAME", "")
    if not app_identity:
        print("AZURE_APP_IDENTITY_NAME not set — skipping app identity provisioning")
        return

    conn = op.get_bind()

    existing = conn.execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :name"),
        {"name": app_identity},
    ).fetchone()

    if not existing:
        # Requires the caller to be the Postgres Entra Admin (pgadmin identity).
        # Creates a cluster-level role mapped to the Entra managed identity.
        conn.execute(
            sa.text("SELECT pgaadauth_create_principal(:name, false, false)"),
            {"name": app_identity},
        )
        print(f"Created Postgres Entra principal: {app_identity}")
    else:
        print(f"Postgres role already exists: {app_identity} — skipping create")

    # DML grants (idempotent — safe to re-run).
    conn.execute(sa.text(f'GRANT CONNECT ON DATABASE konnexa TO "{app_identity}"'))
    conn.execute(sa.text(f'GRANT USAGE ON SCHEMA public TO "{app_identity}"'))
    conn.execute(
        sa.text(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public"
            f' TO "{app_identity}"'
        )
    )
    conn.execute(sa.text(f'GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO "{app_identity}"'))
    # Default privileges cover tables and functions created by future migrations
    # (the pgadmin identity that runs Alembic is the object creator).
    conn.execute(
        sa.text(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{app_identity}"'
        )
    )
    conn.execute(
        sa.text(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f'GRANT EXECUTE ON FUNCTIONS TO "{app_identity}"'
        )
    )
    print(f"Granted DML permissions to: {app_identity}")


def downgrade() -> None:
    pass  # Role removal is a manual operation — not auto-reversed
