"""Initial CRM and dental domain model.

Revision ID: 202605230001
Revises:
Create Date: 2026-05-23
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202605230001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def org_fk(nullable: bool = False) -> sa.Column:
    return sa.Column(
        "organization_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=nullable,
    )


def timestamps() -> tuple[sa.Column, sa.Column]:
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )


def jsonb_default() -> sa.Column:
    return sa.Column(
        "metadata",
        postgresql.JSONB(astext_type=sa.Text()),
        nullable=False,
        server_default=sa.text("'{}'::jsonb"),
    )


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    op.create_table(
        "organizations",
        uuid_pk(),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("timezone", sa.String(length=80), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *timestamps(),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.create_index("ix_organizations_slug", "organizations", ["slug"])

    op.create_table(
        "users",
        uuid_pk(),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=180), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *timestamps(),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "memberships",
        uuid_pk(),
        org_fk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=40), nullable=False, server_default="staff"),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="active"),
        *timestamps(),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),
    )

    op.create_table(
        "contacts",
        uuid_pk(),
        org_fk(),
        sa.Column("display_name", sa.String(length=180), nullable=False),
        sa.Column("given_name", sa.String(length=100), nullable=True),
        sa.Column("family_name", sa.String(length=100), nullable=True),
        sa.Column("lifecycle_stage", sa.String(length=40), nullable=False, server_default="lead"),
        sa.Column("source", sa.String(length=80), nullable=True),
        sa.Column("consent_status", sa.String(length=40), nullable=False, server_default="unknown"),
        jsonb_default(),
        *timestamps(),
    )

    op.create_table(
        "contact_channels",
        uuid_pk(),
        org_fk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_type", sa.String(length=40), nullable=False),
        sa.Column("channel_value", sa.String(length=180), nullable=False),
        sa.Column("provider_identity", sa.String(length=180), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        *timestamps(),
        sa.UniqueConstraint("organization_id", "channel_type", "channel_value", name="uq_contact_channel"),
    )
    op.create_index("ix_contact_channels_contact_id", "contact_channels", ["contact_id"])

    op.create_table(
        "contact_profiles_dental",
        uuid_pk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("external_patient_id", sa.String(length=120), nullable=True),
        sa.Column("preferred_clinic_location", sa.String(length=140), nullable=True),
        sa.Column("dental_notes", sa.Text(), nullable=True),
        *timestamps(),
        sa.UniqueConstraint("contact_id", name="uq_contact_dental_profile"),
    )

    op.create_table(
        "channel_accounts",
        uuid_pk(),
        org_fk(),
        sa.Column("channel_type", sa.String(length=40), nullable=False, server_default="whatsapp"),
        sa.Column("provider", sa.String(length=80), nullable=False),
        sa.Column("provider_account_id", sa.String(length=180), nullable=False),
        sa.Column("display_name", sa.String(length=180), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="active"),
        sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *timestamps(),
    )
    op.create_index("ix_channel_accounts_org_channel", "channel_accounts", ["organization_id", "channel_type"])

    op.create_table(
        "conversations",
        uuid_pk(),
        org_fk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("channel_account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("channel_accounts.id"), nullable=True),
        sa.Column("subject", sa.String(length=180), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="open"),
        sa.Column("priority", sa.String(length=40), nullable=False, server_default="normal"),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_conversations_contact_status", "conversations", ["contact_id", "status"])

    op.create_table(
        "messages",
        uuid_pk(),
        org_fk(),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id"), nullable=True),
        sa.Column("sender_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("direction", sa.String(length=20), nullable=False),
        sa.Column("channel_type", sa.String(length=40), nullable=False, server_default="whatsapp"),
        sa.Column("message_type", sa.String(length=40), nullable=False, server_default="text"),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("provider_message_id", sa.String(length=180), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="queued"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *timestamps(),
    )
    op.create_index("ix_messages_conversation_sent", "messages", ["conversation_id", "sent_at"])
    op.create_index("ix_messages_provider_message_id", "messages", ["provider_message_id"])

    op.create_table(
        "message_events",
        uuid_pk(),
        org_fk(),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("provider_event_id", sa.String(length=180), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *timestamps(),
    )
    op.create_index("ix_message_events_message_id", "message_events", ["message_id"])

    op.create_table(
        "notes",
        uuid_pk(),
        org_fk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_notes_contact_id", "notes", ["contact_id"])

    op.create_table(
        "tasks",
        uuid_pk(),
        org_fk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id"), nullable=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversations.id"), nullable=True),
        sa.Column("assigned_to_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="open"),
        sa.Column("priority", sa.String(length=40), nullable=False, server_default="normal"),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_tasks_contact_status_due", "tasks", ["contact_id", "status", "due_at"])

    op.create_table(
        "tags",
        uuid_pk(),
        org_fk(),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("color", sa.String(length=24), nullable=False, server_default="slate"),
        *timestamps(),
        sa.UniqueConstraint("organization_id", "name", name="uq_tags_org_name"),
    )

    op.create_table(
        "contact_tags",
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tag_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
        sa.UniqueConstraint("contact_id", "tag_id", name="uq_contact_tags_pair"),
    )

    op.create_table(
        "assignments",
        uuid_pk(),
        org_fk(),
        sa.Column("target_type", sa.String(length=40), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_to_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("assigned_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="active"),
        *timestamps(),
    )
    op.create_index("ix_assignments_target", "assignments", ["target_type", "target_id"])

    op.create_table(
        "templates",
        uuid_pk(),
        org_fk(),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.String(length=60), nullable=False),
        sa.Column("channel_type", sa.String(length=40), nullable=False, server_default="whatsapp"),
        sa.Column("language", sa.String(length=16), nullable=False, server_default="en"),
        sa.Column("provider_template_name", sa.String(length=180), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("variables", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="draft"),
        *timestamps(),
    )
    op.create_index("ix_templates_org_kind", "templates", ["organization_id", "kind"])

    op.create_table(
        "campaigns",
        uuid_pk(),
        org_fk(),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("templates.id"), nullable=True),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("audience_filter", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="draft"),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_campaigns_org_status", "campaigns", ["organization_id", "status"])

    op.create_table(
        "campaign_recipients",
        uuid_pk(),
        org_fk(),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messages.id"), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_campaign_recipients_campaign_status", "campaign_recipients", ["campaign_id", "status"])
    op.create_index("ix_campaign_recipients_contact_id", "campaign_recipients", ["contact_id"])

    op.create_table(
        "appointments",
        uuid_pk(),
        org_fk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_appointment_id", sa.String(length=140), nullable=True),
        sa.Column("appointment_type", sa.String(length=80), nullable=False, server_default="consultation"),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="scheduled"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_name", sa.String(length=140), nullable=True),
        sa.Column("location", sa.String(length=140), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_appointments_contact_start", "appointments", ["contact_id", "starts_at"])

    op.create_table(
        "appointment_events",
        uuid_pk(),
        org_fk(),
        sa.Column("appointment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("from_status", sa.String(length=40), nullable=True),
        sa.Column("to_status", sa.String(length=40), nullable=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *timestamps(),
    )
    op.create_index("ix_appointment_events_appointment", "appointment_events", ["appointment_id", "created_at"])

    op.create_table(
        "recall_rules",
        uuid_pk(),
        org_fk(),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("interval_months", sa.Integer(), nullable=False, server_default="6"),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("templates.id"), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        *timestamps(),
    )

    op.create_table(
        "recall_instances",
        uuid_pk(),
        org_fk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recall_rule_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("recall_rules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_appointment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("appointments.id"), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="pending"),
        sa.Column("last_message_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messages.id"), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_recall_instances_due_status", "recall_instances", ["due_at", "status"])

    op.create_table(
        "treatment_followups",
        uuid_pk(),
        org_fk(),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("appointment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("appointments.id"), nullable=True),
        sa.Column("treatment_name", sa.String(length=160), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="pending"),
        sa.Column("notes", sa.Text(), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_treatment_followups_due_status", "treatment_followups", ["due_at", "status"])

    op.create_table(
        "webhook_events",
        uuid_pk(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=True),
        sa.Column("provider", sa.String(length=80), nullable=False),
        sa.Column("provider_event_id", sa.String(length=180), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="received"),
        sa.Column("raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        *timestamps(),
        sa.UniqueConstraint("provider", "provider_event_id", name="uq_webhook_provider_event"),
    )
    op.create_index("ix_webhook_events_status", "webhook_events", ["status"])

    op.create_table(
        "audit_logs",
        uuid_pk(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=80), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        *timestamps(),
    )
    op.create_index("ix_audit_logs_target", "audit_logs", ["target_type", "target_id"])


def downgrade() -> None:
    for table in [
        "audit_logs",
        "webhook_events",
        "treatment_followups",
        "recall_instances",
        "recall_rules",
        "appointment_events",
        "appointments",
        "campaign_recipients",
        "campaigns",
        "templates",
        "assignments",
        "contact_tags",
        "tags",
        "tasks",
        "notes",
        "message_events",
        "messages",
        "conversations",
        "channel_accounts",
        "contact_profiles_dental",
        "contact_channels",
        "contacts",
        "memberships",
        "users",
        "organizations",
    ]:
        op.drop_table(table)

