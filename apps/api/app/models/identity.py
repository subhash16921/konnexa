from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "twilio_status IN ('unprovisioned', 'provisioning', 'active', 'failed')",
            name="twilio_status",
        ),
        CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')",
            name="ck_organizations_approval_status",
        ),
        Index("ix_organizations_approval_status", "approval_status"),
    )

    name: Mapped[str] = mapped_column(String(180), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    timezone: Mapped[str] = mapped_column(String(80), nullable=False, default="Asia/Kolkata")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    seat_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    # India DLT principal-entity id (Story 4.1) — recorded from the DLT portal
    # by platform staff; informational alongside template-level gating.
    dlt_entity_id: Mapped[str | None] = mapped_column(String(40))
    # After-hours auto-reply (WhatsApp inbound). Hours are minutes-of-day in the
    # org's timezone; business_days holds ISO weekday digits (Mon=1 … Sun=7).
    auto_reply_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    business_hours_start: Mapped[int] = mapped_column(Integer, nullable=False, default=540)
    business_hours_end: Mapped[int] = mapped_column(Integer, nullable=False, default=1140)
    business_days: Mapped[str] = mapped_column(String(14), nullable=False, default="123456")
    auto_reply_message: Mapped[str] = mapped_column(String(1000), nullable=False, default="")

    # NULL = platform defaults (settings.recording_retention_days / the
    # standard lead→customer stage list).
    recording_retention_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # DPDP retention: NULL = keep indefinitely. When set, message bodies older
    # than N days are redacted by the retention sweep (metadata/threads kept).
    message_retention_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lifecycle_stages: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    # Team-access policy (owner/admin configurable, RBAC audit 2026-07-16):
    # inbox_visibility "shared" = every agent sees the whole team inbox
    # (Freshdesk/Front default); "personal" = agents see only conversations
    # assigned to them (+ unassigned). agents_claim_unassigned controls whether
    # agents see the unassigned task pool and may claim tasks for themselves.
    inbox_visibility: Mapped[str] = mapped_column(String(20), nullable=False, default="shared")
    agents_claim_unassigned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Security: when true, every member must have MFA enabled — enforced at
    # login (members without it are forced through enrolment).
    require_mfa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Twilio multi-tenancy: each org gets one Twilio subaccount. Only the SID is
    # stored here; the subaccount auth_token lives in Key Vault (see
    # app.services.twilio_provisioning). twilio_status tracks provisioning state:
    # "unprovisioned" | "active" | "failed".
    twilio_subaccount_sid: Mapped[str | None] = mapped_column(String(80), index=True)
    twilio_status: Mapped[str] = mapped_column(String(40), nullable=False, default="unprovisioned")
    # Last provisioning failure message — surfaced in platform admin so ops can
    # diagnose + retry without reading logs. Cleared on successful provisioning.
    twilio_last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Owner must approve every new org before Twilio provisioning starts.
    # "pending" → awaiting approval  "approved" → live  "rejected" → declined
    approval_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")

    # Platform staff member who created this org (nullable for legacy rows).
    created_by_platform_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("platform_users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    memberships: Mapped[list[Membership]] = relationship(back_populates="organization")
    invites: Mapped[list[Invite]] = relationship(back_populates="organization")


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # MFA (TOTP, RFC 6238). totp_secret holds the base32 seed once enrolment
    # begins; mfa_enabled flips true only after the first code is verified.
    # mfa_backup_codes is a list of bcrypt hashes — single-use recovery codes
    # shown once at enable time (never stored in the clear).
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mfa_backup_codes: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    memberships: Mapped[list[Membership]] = relationship(back_populates="user")


class Team(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A sub-team within an org (e.g. "Sales North", "Renewals").

    Members carry an optional team_id. A supervisor WITH a team is scoped to
    that team's call data (see services/call_visibility.py); a supervisor
    without one keeps the org-wide view, so small orgs are unaffected.
    """

    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_team_org_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)


class Membership(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),
        CheckConstraint(
            "role IN ('owner', 'admin', 'supervisor', 'agent', 'viewer')",
            name="role",
        ),
        CheckConstraint("status IN ('active', 'inactive')", name="status"),
        CheckConstraint(
            "availability_status IN ('available', 'busy', 'break', 'offline')",
            name="availability_status",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(40), nullable=False, default="agent")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")
    billing_access: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    availability_status: Mapped[str] = mapped_column(String(20), nullable=False, default="offline")
    # Optional sub-team. Deleting a team detaches its members (SET NULL) —
    # a detached supervisor silently regains the org-wide default.
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    # Not-Ready reason code (AUX code), e.g. "lunch" | "meeting" | "training".
    # Only meaningful while availability_status is a not-ready state ("break").
    availability_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="memberships")
    user: Mapped[User] = relationship(back_populates="memberships")


class MemberSkill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A skill tag on an agent (e.g. "spanish", "billing", "enterprise").

    Drives skills-based inbound routing: an inbound number can require a skill,
    and only agents carrying it are preferred (see services/call_routing.py).
    """

    __tablename__ = "member_skills"
    __table_args__ = (
        UniqueConstraint("membership_id", "skill", name="uq_member_skill"),
        Index("ix_member_skills_org_skill", "organization_id", "skill"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memberships.id", ondelete="CASCADE"), nullable=False
    )
    skill: Mapped[str] = mapped_column(String(40), nullable=False)


class PlatformUser(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Konnexa-internal staff (sales, admins). Completely separate from tenant users."""

    __tablename__ = "platform_users"
    __table_args__ = (
        CheckConstraint(
            "platform_role IN ('platform_admin', 'sales')",
            name="ck_platform_users_role",
        ),
        UniqueConstraint("email", name="uq_platform_users_email"),
        Index("ix_platform_users_email", "email", unique=True),
    )

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    # Nullable: staff created via invite link have no password until they set one.
    password_hash: Mapped[str | None] = mapped_column(String(256), nullable=True)
    platform_role: Mapped[str] = mapped_column(String(40), nullable=False, default="sales")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    audit_logs: Mapped[list[PlatformAuditLog]] = relationship(back_populates="actor")


class PlatformAuditLog(UUIDPrimaryKeyMixin, Base):
    """Immutable log of every action taken by platform staff. Never deleted."""

    __tablename__ = "platform_audit_logs"
    __table_args__ = (
        Index("ix_platform_audit_logs_actor_id", "actor_id"),
        Index("ix_platform_audit_logs_created_at", "created_at"),
    )

    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("platform_users.id", ondelete="SET NULL"), nullable=True
    )
    actor_email: Mapped[str] = mapped_column(String(320), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    actor: Mapped[PlatformUser | None] = relationship(back_populates="audit_logs")


class PasswordToken(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single-use, expiring token for owner invites and (later) password resets.

    Only the sha256 hash of the raw token is stored — the raw value appears once
    in the link sent to the user and is never persisted.
    """

    __tablename__ = "password_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('owner_invite', 'password_reset')",
            name="ck_password_tokens_purpose",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    purpose: Mapped[str] = mapped_column(String(30), nullable=False, default="owner_invite")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PlatformPasswordToken(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single-use, expiring token for platform staff invites and password resets.

    Mirrors PasswordToken but lives on the separate platform identity plane —
    only the sha256 hash of the raw token is stored.
    """

    __tablename__ = "platform_password_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('staff_invite', 'password_reset')",
            name="ck_platform_password_tokens_purpose",
        ),
    )

    platform_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("platform_users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    purpose: Mapped[str] = mapped_column(String(30), nullable=False, default="staff_invite")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Invite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'supervisor', 'agent', 'viewer')", name="role"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(40), nullable=False, default="agent")
    # Only the sha256 hash of the raw invite token is stored — the raw value is
    # returned once at creation and never persisted (same rules as password_tokens).
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=lambda: datetime.now(UTC) + timedelta(days=7),
    )
    accepted_at: Mapped[datetime | None] = mapped_column(nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="invites")


class OrgSSOConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-organization OIDC single sign-on. Opt-in: an org with no row here
    uses email + password as normal. `email_domain` captures which login
    emails route to this org's IdP. `enforced` = SSO-only (password login
    disabled for this domain); default False keeps password login available.
    The client_secret is an IdP credential — stored here (tenant-scoped), like
    the Twilio subaccount token pattern."""

    __tablename__ = "org_sso_configs"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_sso_org"),
        UniqueConstraint("email_domain", name="uq_sso_domain"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="oidc")
    email_domain: Mapped[str] = mapped_column(String(180), nullable=False)
    # OIDC discovery document URL (e.g. Entra:
    # https://login.microsoftonline.com/<tenant>/v2.0/.well-known/openid-configuration)
    discovery_url: Mapped[str] = mapped_column(String(500), nullable=False)
    client_id: Mapped[str] = mapped_column(String(200), nullable=False)
    client_secret: Mapped[str] = mapped_column(String(500), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    enforced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Domain ownership: SSO only routes/enforces once the org proves it controls
    # email_domain via a DNS TXT record (konnexa-verification=<token>).
    verification_token: Mapped[str] = mapped_column(String(80), nullable=False)
    domain_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
