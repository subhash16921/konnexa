"""Enable PostgreSQL Row-Level Security on all tenant-scoped tables.

Each protected table gets:
  ENABLE ROW LEVEL SECURITY  — activates the RLS machinery
  FORCE ROW LEVEL SECURITY   — enforces policies even for the table owner / azure_pg_admin
  A single policy that allows access only when app.organization_id matches the row's
  organization_id column.  Empty / unset = NULL after NULLIF → policy evaluates to FALSE
  → zero rows visible (safe default for workers and unauthenticated requests).

Tables skipped intentionally:
  organizations, users         — no organization_id column
  memberships, invites         — accessed in pre-auth flows (login, invite accept) where
                                 the JWT / org context is not yet established
  contact_tags                 — pure junction table, no organization_id column
  webhook_events, audit_logs   — nullable organization_id (inbound webhooks before routing)

Revision ID: 202606290001
Revises: 202606280001
"""

from alembic import op

revision: str = "202606290001"
down_revision: str | None = "202606280001"
branch_labels = None
depends_on = None

# Tables to protect. Order does not matter for DDL but grouping by domain aids review.
_RLS_TABLES = [
    # CRM
    "contacts",
    "contact_channels",
    "notes",
    "tasks",
    "tags",
    "assignments",
    # Messaging
    "channel_accounts",
    "conversations",
    "messages",
    "message_events",
    # Calls
    "calls",
    # Templates & campaigns
    "templates",
    "campaigns",
    "campaign_recipients",
    # Dialler
    "disposition_codes",
    "dnc_entries",
    "campaign_sessions",
    "campaign_calls",
    # Dental tables (appointments, appointment_events, recall_rules, recall_instances,
    # treatment_followups) are not yet in any migration — add RLS when their CREATE TABLE
    # migration lands.
]

_POLICY_EXPR = (
    "organization_id = NULLIF(current_setting('app.organization_id', TRUE), '')::uuid"
)


def upgrade() -> None:
    for table in _RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # FORCE ensures the policy applies even to the table owner (e.g. azure_pg_admin).
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_rls ON {table} "
            f"USING ({_POLICY_EXPR}) "
            f"WITH CHECK ({_POLICY_EXPR})"
        )


def downgrade() -> None:
    for table in reversed(_RLS_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_rls ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
