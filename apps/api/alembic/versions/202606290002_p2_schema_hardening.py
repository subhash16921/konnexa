"""P2 schema hardening: break calls↔campaign_calls FK cycle + CHECK constraints on enum columns.

- Drops calls.campaign_call_id (the back-reference that caused the cycle).
  The canonical link is campaign_calls.call_id → calls.id (set by the Twilio webhook);
  call→campaign_call lookups now use that index (ix_campaign_calls_call_id).
- Adds CHECK constraints for every bounded enum column across all tenant tables.
  Open-ended columns (lifecycle_stage, message_type, target_type, template.kind) are
  intentionally excluded.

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


def upgrade() -> None:
    # ── Break FK cycle: drop calls.campaign_call_id ───────────────────────────
    op.drop_constraint(
        "fk_calls_campaign_call_id_campaign_calls", "calls", type_="foreignkey"
    )
    op.drop_column("calls", "campaign_call_id")

    # ── CHECK constraints — contacts ──────────────────────────────────────────
    op.create_check_constraint(
        "ck_contacts_consent_status",
        "contacts",
        "consent_status IN ('unknown', 'opted_in', 'opted_out')",
    )
    op.create_check_constraint(
        "ck_contact_channels_channel_type",
        "contact_channels",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    )

    # ── CHECK constraints — tasks / assignments ───────────────────────────────
    op.create_check_constraint(
        "ck_tasks_status",
        "tasks",
        "status IN ('open', 'in_progress', 'completed', 'cancelled')",
    )
    op.create_check_constraint(
        "ck_tasks_priority",
        "tasks",
        "priority IN ('low', 'normal', 'high', 'urgent')",
    )
    op.create_check_constraint(
        "ck_assignments_status",
        "assignments",
        "status IN ('active', 'removed')",
    )

    # ── CHECK constraints — identity ──────────────────────────────────────────
    op.create_check_constraint(
        "ck_organizations_twilio_status",
        "organizations",
        "twilio_status IN ('unprovisioned', 'provisioning', 'active', 'failed')",
    )
    op.create_check_constraint(
        "ck_memberships_role",
        "memberships",
        "role IN ('owner', 'admin', 'staff')",
    )
    op.create_check_constraint(
        "ck_memberships_status",
        "memberships",
        "status IN ('active', 'inactive')",
    )
    op.create_check_constraint(
        "ck_memberships_availability_status",
        "memberships",
        "availability_status IN ('online', 'offline', 'break')",
    )
    op.create_check_constraint(
        "ck_invites_role",
        "invites",
        "role IN ('owner', 'admin', 'staff')",
    )

    # ── CHECK constraints — calls ─────────────────────────────────────────────
    op.create_check_constraint(
        "ck_calls_direction",
        "calls",
        "direction IN ('inbound', 'outbound')",
    )
    op.create_check_constraint(
        "ck_calls_call_type",
        "calls",
        "call_type IN ('pstn', 'webrtc')",
    )
    op.create_check_constraint(
        "ck_calls_status",
        "calls",
        "status IN ('queued', 'initiated', 'ringing', 'in-progress', 'completed',"
        " 'busy', 'no-answer', 'failed', 'canceled')",
    )

    # ── CHECK constraints — messaging ─────────────────────────────────────────
    op.create_check_constraint(
        "ck_channel_accounts_channel_type",
        "channel_accounts",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    )
    op.create_check_constraint(
        "ck_channel_accounts_status",
        "channel_accounts",
        "status IN ('active', 'inactive')",
    )
    op.create_check_constraint(
        "ck_conversations_channel_type",
        "conversations",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    )
    op.create_check_constraint(
        "ck_conversations_status",
        "conversations",
        "status IN ('open', 'pending', 'resolved', 'archived')",
    )
    op.create_check_constraint(
        "ck_conversations_priority",
        "conversations",
        "priority IN ('low', 'normal', 'high', 'urgent')",
    )
    op.create_check_constraint(
        "ck_messages_direction",
        "messages",
        "direction IN ('inbound', 'outbound')",
    )
    op.create_check_constraint(
        "ck_messages_channel_type",
        "messages",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    )
    op.create_check_constraint(
        "ck_messages_status",
        "messages",
        "status IN ('queued', 'sent', 'delivered', 'read', 'failed', 'received', 'undelivered')",
    )

    # ── CHECK constraints — templates / campaigns ─────────────────────────────
    op.create_check_constraint(
        "ck_templates_channel_type",
        "templates",
        "channel_type IN ('voice', 'sms', 'whatsapp')",
    )
    op.create_check_constraint(
        "ck_templates_status",
        "templates",
        "status IN ('draft', 'submitted', 'approved', 'rejected')",
    )
    op.create_check_constraint(
        "ck_campaigns_campaign_type",
        "campaigns",
        "campaign_type IN ('whatsapp', 'sms', 'voice')",
    )
    op.create_check_constraint(
        "ck_campaigns_status",
        "campaigns",
        "status IN ('draft', 'scheduled', 'active', 'paused', 'completed', 'cancelled',"
        " 'archived')",
    )
    op.create_check_constraint(
        "ck_campaign_recipients_status",
        "campaign_recipients",
        "status IN ('pending', 'sent', 'delivered', 'failed', 'dialling', 'exhausted')",
    )

    # ── CHECK constraints — dialler ───────────────────────────────────────────
    op.create_check_constraint(
        "ck_campaign_sessions_status",
        "campaign_sessions",
        "status IN ('active', 'paused', 'ended')",
    )
    op.create_check_constraint(
        "ck_dnc_entries_source",
        "dnc_entries",
        "source IN ('manual', 'csv_upload', 'agent_flag')",
    )


def downgrade() -> None:
    # DROP CHECK constraints in reverse order
    op.drop_constraint("ck_dnc_entries_source", "dnc_entries", type_="check")
    op.drop_constraint("ck_campaign_sessions_status", "campaign_sessions", type_="check")
    op.drop_constraint("ck_campaign_recipients_status", "campaign_recipients", type_="check")
    op.drop_constraint("ck_campaigns_status", "campaigns", type_="check")
    op.drop_constraint("ck_campaigns_campaign_type", "campaigns", type_="check")
    op.drop_constraint("ck_templates_status", "templates", type_="check")
    op.drop_constraint("ck_templates_channel_type", "templates", type_="check")
    op.drop_constraint("ck_messages_status", "messages", type_="check")
    op.drop_constraint("ck_messages_channel_type", "messages", type_="check")
    op.drop_constraint("ck_messages_direction", "messages", type_="check")
    op.drop_constraint("ck_conversations_priority", "conversations", type_="check")
    op.drop_constraint("ck_conversations_status", "conversations", type_="check")
    op.drop_constraint("ck_conversations_channel_type", "conversations", type_="check")
    op.drop_constraint("ck_channel_accounts_status", "channel_accounts", type_="check")
    op.drop_constraint("ck_channel_accounts_channel_type", "channel_accounts", type_="check")
    op.drop_constraint("ck_calls_status", "calls", type_="check")
    op.drop_constraint("ck_calls_call_type", "calls", type_="check")
    op.drop_constraint("ck_calls_direction", "calls", type_="check")
    op.drop_constraint("ck_invites_role", "invites", type_="check")
    op.drop_constraint("ck_memberships_availability_status", "memberships", type_="check")
    op.drop_constraint("ck_memberships_status", "memberships", type_="check")
    op.drop_constraint("ck_memberships_role", "memberships", type_="check")
    op.drop_constraint("ck_organizations_twilio_status", "organizations", type_="check")
    op.drop_constraint("ck_assignments_status", "assignments", type_="check")
    op.drop_constraint("ck_tasks_priority", "tasks", type_="check")
    op.drop_constraint("ck_tasks_status", "tasks", type_="check")
    op.drop_constraint("ck_contact_channels_channel_type", "contact_channels", type_="check")
    op.drop_constraint("ck_contacts_consent_status", "contacts", type_="check")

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
