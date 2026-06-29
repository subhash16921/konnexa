"""Fix channel_accounts RLS: allow unrestricted SELECT for inbound call routing.

Cross-tenant routing (finding which org owns a phone number) is a system-level
operation that must work without a tenant context — Twilio webhooks carry no user
auth. The combined FOR ALL policy is split into per-command policies so SELECT
remains open (routing metadata is not sensitive) while writes stay tenant-scoped.

This follows the PostgreSQL multi-tenant RLS pattern for lookup/routing tables:
  - SELECT: USING (true) — any connection can read channel accounts
  - INSERT/UPDATE/DELETE: tenant-scoped USING/WITH CHECK

Revision ID: 202606290003
Revises: 202606290002
"""

from alembic import op

revision: str = "202606290003"
down_revision: str | None = "202606290002"
branch_labels = None
depends_on = None

_TABLE = "channel_accounts"
_EXPR = "organization_id = NULLIF(current_setting('app.organization_id', TRUE), '')::uuid"


def upgrade() -> None:
    # Drop the combined FOR ALL policy
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_rls ON {_TABLE}")

    # SELECT: unrestricted — Twilio webhooks must resolve which org owns a number
    op.execute(
        f"CREATE POLICY {_TABLE}_select ON {_TABLE} "
        f"FOR SELECT USING (true)"
    )
    # Writes: scoped to the current tenant
    op.execute(
        f"CREATE POLICY {_TABLE}_insert ON {_TABLE} "
        f"FOR INSERT WITH CHECK ({_EXPR})"
    )
    op.execute(
        f"CREATE POLICY {_TABLE}_update ON {_TABLE} "
        f"FOR UPDATE USING ({_EXPR}) WITH CHECK ({_EXPR})"
    )
    op.execute(
        f"CREATE POLICY {_TABLE}_delete ON {_TABLE} "
        f"FOR DELETE USING ({_EXPR})"
    )


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_select ON {_TABLE}")
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_insert ON {_TABLE}")
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_update ON {_TABLE}")
    op.execute(f"DROP POLICY IF EXISTS {_TABLE}_delete ON {_TABLE}")

    op.execute(
        f"CREATE POLICY {_TABLE}_rls ON {_TABLE} "
        f"USING ({_EXPR}) WITH CHECK ({_EXPR})"
    )
