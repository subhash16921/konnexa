"""Provision the API runtime identity as a non-admin Entra Postgres user.

Runs only in Azure deployments (skipped when AZURE_POSTGRES_HOST is not set).
The migration job authenticates as the pgadmin managed identity (Postgres Entra
Admin). pgaadauth_create_principal is only available in the 'postgres' system
database, so a separate psycopg connection is opened there using the current
identity's Entra token; GRANT statements then run on the 'konnexa' database
via the standard Alembic connection.

Idempotent: checks pg_roles before creating; GRANT / ALTER DEFAULT PRIVILEGES
are safe to re-run.
"""

from __future__ import annotations

import os

import sqlalchemy as sa

from alembic import op

revision = "202607030002"
down_revision = "202607030001"
branch_labels = None
depends_on = None

_PG_TOKEN_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"


def _register_entra_principal(pg_host: str, pgadmin_user: str, app_identity: str) -> None:
    """Connect to the 'postgres' system database as the pgadmin identity and
    call pgaadauth_create_principal, which is not available in other databases."""
    import psycopg
    from azure.identity import DefaultAzureCredential

    token = DefaultAzureCredential().get_token(_PG_TOKEN_SCOPE).token
    with psycopg.connect(
        host=pg_host,
        dbname="postgres",
        user=pgadmin_user,
        password=token,
        sslmode="require",
        autocommit=True,
    ) as admin_conn:
        with admin_conn.cursor() as cur:
            cur.execute(
                "SELECT pgaadauth_create_principal(%s, false, false)",
                [app_identity],
            )
    print(f"Created Postgres Entra principal: {app_identity}")


def upgrade() -> None:
    if not os.environ.get("AZURE_POSTGRES_HOST"):
        return  # local / test — no Entra identities to provision

    app_identity = os.environ.get("AZURE_APP_IDENTITY_NAME", "")
    if not app_identity:
        print("AZURE_APP_IDENTITY_NAME not set — skipping app identity provisioning")
        return

    pg_host = os.environ["AZURE_POSTGRES_HOST"]
    pgadmin_user = os.environ["AZURE_POSTGRES_USER"]  # pgadmin identity name

    conn = op.get_bind()

    existing = conn.execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :name"),
        {"name": app_identity},
    ).fetchone()

    if not existing:
        _register_entra_principal(pg_host, pgadmin_user, app_identity)
    else:
        print(f"Postgres role already exists: {app_identity} — skipping create")

    # DML grants run on the 'konnexa' database via the Alembic connection.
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
