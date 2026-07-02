"""power_dialler

Revision ID: 202606160001
Revises: 428ca326ac08
Create Date: 2026-06-16

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "202606160001"
down_revision: str | None = "428ca326ac08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ── disposition_codes ────────────────────────────────────────────────────
    op.create_table(
        "disposition_codes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("triggers_dnc", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("retry_after_min", sa.Integer(), nullable=True),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_disposition_codes_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_disposition_codes")),
        sa.UniqueConstraint("organization_id", "code", name="uq_disposition_codes_org_code"),
    )
    op.create_index(
        "ix_disposition_codes_organization_id", "disposition_codes", ["organization_id"]
    )

    # ── dnc_entries ──────────────────────────────────────────────────────────
    op.create_table(
        "dnc_entries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=False),
        sa.Column("added_by_user_id", sa.UUID(), nullable=True),
        sa.Column(
            "source", sa.String(length=40), nullable=False, server_default=sa.text("'manual'")
        ),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["added_by_user_id"],
            ["users.id"],
            name=op.f("fk_dnc_entries_added_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_dnc_entries_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dnc_entries")),
        sa.UniqueConstraint("organization_id", "phone", name="uq_dnc_entries_org_phone"),
    )
    op.create_index("ix_dnc_entries_org_phone", "dnc_entries", ["organization_id", "phone"])

    # ── campaign_sessions ────────────────────────────────────────────────────
    op.create_table(
        "campaign_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("campaign_id", sa.UUID(), nullable=False),
        sa.Column("agent_user_id", sa.UUID(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), nullable=False, server_default=sa.text("'active'")
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_user_id"],
            ["users.id"],
            name=op.f("fk_campaign_sessions_agent_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id"],
            ["campaigns.id"],
            name=op.f("fk_campaign_sessions_campaign_id_campaigns"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_campaign_sessions_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campaign_sessions")),
    )
    op.create_index(
        "ix_campaign_sessions_campaign_status", "campaign_sessions", ["campaign_id", "status"]
    )
    op.create_index(
        "ix_campaign_sessions_agent_status", "campaign_sessions", ["agent_user_id", "status"]
    )
    # One active/paused session per agent at a time
    op.create_index(
        "uq_campaign_sessions_agent_active",
        "campaign_sessions",
        ["agent_user_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('active', 'paused')"),
    )

    # ── campaign_calls ───────────────────────────────────────────────────────
    op.create_table(
        "campaign_calls",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("campaign_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("campaign_recipient_id", sa.UUID(), nullable=False),
        sa.Column("call_id", sa.UUID(), nullable=True),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("disposition_code", sa.String(length=40), nullable=True),
        sa.Column("disposition_note", sa.Text(), nullable=True),
        sa.Column("acw_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acw_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scheduled_callback_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id"],
            ["campaigns.id"],
            name=op.f("fk_campaign_calls_campaign_id_campaigns"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["campaign_recipient_id"],
            ["campaign_recipients.id"],
            name=op.f("fk_campaign_calls_campaign_recipient_id_campaign_recipients"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["call_id"],
            ["calls.id"],
            name=op.f("fk_campaign_calls_call_id_calls"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_campaign_calls_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["campaign_sessions.id"],
            name=op.f("fk_campaign_calls_session_id_campaign_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campaign_calls")),
    )
    op.create_index(
        "ix_campaign_calls_campaign_created", "campaign_calls", ["campaign_id", "created_at"]
    )
    op.create_index("ix_campaign_calls_session_id", "campaign_calls", ["session_id"])
    op.create_index("ix_campaign_calls_call_id", "campaign_calls", ["call_id"])

    # ── extend campaigns ─────────────────────────────────────────────────────
    op.add_column(
        "campaigns",
        sa.Column(
            "campaign_type",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'whatsapp'"),
        ),
    )
    op.add_column("campaigns", sa.Column("channel_account_id", sa.UUID(), nullable=True))
    op.add_column("campaigns", sa.Column("calling_hours_start", sa.Time(), nullable=True))
    op.add_column("campaigns", sa.Column("calling_hours_end", sa.Time(), nullable=True))
    op.add_column("campaigns", sa.Column("campaign_timezone", sa.String(length=80), nullable=True))
    op.add_column(
        "campaigns",
        sa.Column("max_daily_attempts", sa.Integer(), nullable=False, server_default=sa.text("3")),
    )
    op.add_column(
        "campaigns",
        sa.Column(
            "acw_timeout_seconds", sa.Integer(), nullable=False, server_default=sa.text("30")
        ),
    )
    op.add_column(
        "campaigns",
        sa.Column("amd_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("campaigns", sa.Column("voicemail_recording_url", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_campaigns_channel_account_id_channel_accounts"),
        "campaigns",
        "channel_accounts",
        ["channel_account_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # ── extend campaign_recipients ───────────────────────────────────────────
    op.add_column(
        "campaign_recipients",
        sa.Column("daily_attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "campaign_recipients",
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "campaign_recipients", sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "campaign_recipients",
        sa.Column("is_dnc", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    # ── extend calls ─────────────────────────────────────────────────────────
    op.add_column("calls", sa.Column("agent_user_id", sa.UUID(), nullable=True))
    op.add_column("calls", sa.Column("campaign_call_id", sa.UUID(), nullable=True))
    op.add_column("calls", sa.Column("conference_sid", sa.String(length=80), nullable=True))
    op.add_column("calls", sa.Column("disposition", sa.String(length=40), nullable=True))
    op.create_foreign_key(
        op.f("fk_calls_agent_user_id_users"),
        "calls",
        "users",
        ["agent_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_calls_campaign_call_id_campaign_calls"),
        "calls",
        "campaign_calls",
        ["campaign_call_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    # ── revert calls extensions ──────────────────────────────────────────────
    op.drop_constraint(
        op.f("fk_calls_campaign_call_id_campaign_calls"), "calls", type_="foreignkey"
    )
    op.drop_constraint(op.f("fk_calls_agent_user_id_users"), "calls", type_="foreignkey")
    op.drop_column("calls", "disposition")
    op.drop_column("calls", "conference_sid")
    op.drop_column("calls", "campaign_call_id")
    op.drop_column("calls", "agent_user_id")

    # ── revert campaign_recipients extensions ────────────────────────────────
    op.drop_column("campaign_recipients", "is_dnc")
    op.drop_column("campaign_recipients", "next_retry_at")
    op.drop_column("campaign_recipients", "last_attempt_at")
    op.drop_column("campaign_recipients", "daily_attempt_count")

    # ── revert campaigns extensions ──────────────────────────────────────────
    op.drop_constraint(
        op.f("fk_campaigns_channel_account_id_channel_accounts"), "campaigns", type_="foreignkey"
    )
    op.drop_column("campaigns", "voicemail_recording_url")
    op.drop_column("campaigns", "amd_enabled")
    op.drop_column("campaigns", "acw_timeout_seconds")
    op.drop_column("campaigns", "max_daily_attempts")
    op.drop_column("campaigns", "campaign_timezone")
    op.drop_column("campaigns", "calling_hours_end")
    op.drop_column("campaigns", "calling_hours_start")
    op.drop_column("campaigns", "channel_account_id")
    op.drop_column("campaigns", "campaign_type")

    # ── drop new tables ──────────────────────────────────────────────────────
    op.drop_index("ix_campaign_calls_call_id", table_name="campaign_calls")
    op.drop_index("ix_campaign_calls_session_id", table_name="campaign_calls")
    op.drop_index("ix_campaign_calls_campaign_created", table_name="campaign_calls")
    op.drop_table("campaign_calls")

    op.drop_index("uq_campaign_sessions_agent_active", table_name="campaign_sessions")
    op.drop_index("ix_campaign_sessions_agent_status", table_name="campaign_sessions")
    op.drop_index("ix_campaign_sessions_campaign_status", table_name="campaign_sessions")
    op.drop_table("campaign_sessions")

    op.drop_index("ix_dnc_entries_org_phone", table_name="dnc_entries")
    op.drop_table("dnc_entries")

    op.drop_index("ix_disposition_codes_organization_id", table_name="disposition_codes")
    op.drop_table("disposition_codes")
