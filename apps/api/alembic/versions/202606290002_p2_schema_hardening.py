"""P2 schema hardening: break calls↔campaign_calls FK cycle + CHECK constraints on enum columns.

- Drops calls.campaign_call_id (the back-reference that caused the cycle).
  The canonical link is campaign_calls.call_id → calls.id (set by the Twilio webhook);
  call→campaign_call lookups now use that index (ix_campaign_calls_call_id).
- Adds CHECK constraints for every bounded enum column across all tenant tables.
  Open-ended columns (lifecycle_stage, message_type, target_type, template.kind) are
  intentionally excluded.
- Constraints are added NOT VALID so existing DEV/test data is not retroactively scanned;
  only new inserts/updates are enforced. Run VALIDATE CONSTRAINT per-table to backfill.

Revision ID: 202606290002
Revises: 202606290001
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202606290002"
down_revision: str | None = "202606290001"
branch_labels = None
depends_on = None

# All CHECK constraints are added NOT VALID to avoid scanning existing rows.
# This is safe for DEV where test data may not conform; production rows are clean
# because the application has always enforced these values in code.
_CHECKS: list[tuple[str, str, str]] = [
    # contacts
    (
        "contacts",
        "ck_contacts_consent_status",
        "consent_status IN ('unknown', 'opted_in', 'opted_out')",
    ),
    # contact_channels
    (
        "contact_channels",
        "ck_contact_channels_channel_type",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    ),
    # tasks
    ("tasks", "ck_tasks_status", "status IN ('open', 'in_progress', 'completed', 'cancelled')"),
    ("tasks", "ck_tasks_priority", "priority IN ('low', 'normal', 'high', 'urgent')"),
    # assignments
    ("assignments", "ck_assignments_status", "status IN ('active', 'removed')"),
    # identity
    (
        "organizations",
        "ck_organizations_twilio_status",
        "twilio_status IN ('unprovisioned', 'provisioning', 'active', 'failed')",
    ),
    ("memberships", "ck_memberships_role", "role IN ('owner', 'admin', 'staff')"),
    ("memberships", "ck_memberships_status", "status IN ('active', 'inactive')"),
    (
        "memberships",
        "ck_memberships_availability_status",
        "availability_status IN ('online', 'offline', 'break')",
    ),
    ("invites", "ck_invites_role", "role IN ('owner', 'admin', 'staff')"),
    # calls
    ("calls", "ck_calls_direction", "direction IN ('inbound', 'outbound')"),
    ("calls", "ck_calls_call_type", "call_type IN ('pstn', 'webrtc')"),
    (
        "calls",
        "ck_calls_status",
        "status IN ('queued', 'initiated', 'ringing', 'in-progress', 'completed',"
        " 'busy', 'no-answer', 'failed', 'canceled')",
    ),
    # channel_accounts
    (
        "channel_accounts",
        "ck_channel_accounts_channel_type",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    ),
    ("channel_accounts", "ck_channel_accounts_status", "status IN ('active', 'inactive')"),
    # conversations
    (
        "conversations",
        "ck_conversations_channel_type",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    ),
    (
        "conversations",
        "ck_conversations_status",
        "status IN ('open', 'pending', 'resolved', 'archived')",
    ),
    (
        "conversations",
        "ck_conversations_priority",
        "priority IN ('low', 'normal', 'high', 'urgent')",
    ),
    # messages
    ("messages", "ck_messages_direction", "direction IN ('inbound', 'outbound')"),
    (
        "messages",
        "ck_messages_channel_type",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    ),
    (
        "messages",
        "ck_messages_status",
        "status IN ('queued', 'sent', 'delivered', 'read', 'failed', 'received', 'undelivered')",
    ),
    # templates
    (
        "templates",
        "ck_templates_channel_type",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    ),
    (
        "templates",
        "ck_templates_status",
        "status IN ('draft', 'submitted', 'approved', 'rejected')",
    ),
    # campaigns
    (
        "campaigns",
        "ck_campaigns_campaign_type",
        "campaign_type IN ('whatsapp', 'sms', 'voice')",
    ),
    (
        "campaigns",
        "ck_campaigns_status",
        "status IN ('draft', 'scheduled', 'active', 'paused', 'completed', 'cancelled',"
        " 'archived')",
    ),
    # campaign_recipients
    (
        "campaign_recipients",
        "ck_campaign_recipients_status",
        "status IN ('pending', 'sent', 'delivered', 'failed', 'dialling', 'exhausted')",
    ),
    # dialler
    (
        "campaign_sessions",
        "ck_campaign_sessions_status",
        "status IN ('active', 'paused', 'ended')",
    ),
    (
        "dnc_entries",
        "ck_dnc_entries_source",
        "source IN ('manual', 'csv_upload', 'agent_flag')",
    ),
]


def upgrade() -> None:
    # ── Break FK cycle: drop calls.campaign_call_id ───────────────────────────
    op.drop_constraint("fk_calls_campaign_call_id_campaign_calls", "calls", type_="foreignkey")
    op.drop_column("calls", "campaign_call_id")

    # ── CHECK constraints (NOT VALID — skip scanning existing rows) ───────────
    for table, name, expr in _CHECKS:
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({expr}) NOT VALID")


def downgrade() -> None:
    # DROP CHECK constraints in reverse order
    for table, name, _expr in reversed(_CHECKS):
        op.drop_constraint(name, table, type_="check")

    # Restore calls.campaign_call_id
    op.add_column(
        "calls",
        sa.Column("campaign_call_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_calls_campaign_call_id_campaign_calls",
        "calls",
        "campaign_calls",
        ["campaign_call_id"],
        ["id"],
        ondelete="SET NULL",
    )
