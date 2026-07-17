from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.passwords import validate_password_strength


class RegisterRequest(BaseModel):
    org_name: str = Field(min_length=1, max_length=180)
    org_slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")
    full_name: str = Field(min_length=1, max_length=180)
    email: EmailStr
    password: str = Field(min_length=8)

    _check_password = field_validator("password")(staticmethod(validate_password_strength))
    seat_limit: int = Field(
        default=5,
        ge=1,
        le=100,
        deprecated=True,
        description="Ignored: self-serve orgs always start on the 2-seat trial; "
        "Konnexa staff raise seats after purchase.",
    )


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginResult(BaseModel):
    """Login outcome. When MFA is enabled the caller gets an `mfa_token` (first
    factor proven) and must exchange it via /auth/mfa/verify — no access token
    yet. `enrollment_required` means the org mandates MFA and this user hasn't
    set it up: they're let in but the UI must force enrolment."""

    access_token: str | None = None
    token_type: str = "bearer"
    mfa_required: bool = False
    mfa_token: str | None = None
    enrollment_required: bool = False


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MfaCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class MfaEnableResponse(BaseModel):
    backup_codes: list[str]


class MfaVerifyRequest(BaseModel):
    mfa_token: str = Field(min_length=10)
    code: str = Field(min_length=6, max_length=20)


class MfaStatusResponse(BaseModel):
    enabled: bool
    org_required: bool


class MeResponse(BaseModel):
    user_id: str
    email: str
    full_name: str
    organization_id: str
    role: str
    billing_access: bool = False
    mfa_enabled: bool = False
    org_requires_mfa: bool = False


class InviteCreate(BaseModel):
    email: EmailStr
    role: str = Field(default="agent", pattern=r"^(admin|supervisor|agent|viewer)$")


class InviteRead(BaseModel):
    id: uuid.UUID
    # Raw token — present ONLY in the creation response (used to build the
    # invite link). Stored hashed; list endpoints return None.
    token: str | None = None
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None = None

    model_config = {"from_attributes": True}


class InviteDetails(BaseModel):
    """Public details returned when a member opens their invite link."""

    invite_id: uuid.UUID
    org_name: str
    email: str
    role: str


class AcceptInviteRequest(BaseModel):
    token: str = Field(min_length=20, max_length=120)
    full_name: str = Field(min_length=1, max_length=180)
    password: str = Field(min_length=8)

    _check_password = field_validator("password")(staticmethod(validate_password_strength))


class SetPasswordDetails(BaseModel):
    """Public details returned when a user opens their set-password link."""

    email: str
    full_name: str
    org_name: str


class SetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=120)
    password: str = Field(min_length=8)

    _check_password = field_validator("password")(staticmethod(validate_password_strength))


class ChangePasswordRequest(BaseModel):
    """Signed-in user changing their own password (needs the current one)."""

    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8)

    _check_password = field_validator("new_password")(staticmethod(validate_password_strength))


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class MemberRead(BaseModel):
    id: str  # membership id
    user_id: str
    email: str
    full_name: str
    role: str
    status: str
    billing_access: bool = False
    team_id: str | None = None


class MemberUpdate(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(admin|supervisor|agent|viewer)$")
    status: str | None = Field(default=None, pattern=r"^(active|inactive)$")
    billing_access: bool | None = None
    # uuid string to move into a team; JSON null detaches. Sentinel default
    # distinguishes "not sent" from "sent null" (exclude_unset handles it).
    team_id: uuid.UUID | None = None


class OrgRead(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    seat_limit: int
    is_active: bool
    twilio_status: str
    # After-hours auto-reply (ID-37) — hours are minutes-of-day in the org's
    # timezone; business_days holds ISO weekday digits (Mon=1 … Sun=7).
    auto_reply_enabled: bool = False
    business_hours_start: int = 540
    business_hours_end: int = 1140
    business_days: str = "123456"
    auto_reply_message: str = ""
    # NULL = the platform default pipeline (lead → prospect → customer → inactive).
    lifecycle_stages: list[str] | None = None
    # Team-access policy (owner/admin decide): shared inbox vs personal, and
    # whether agents may see/claim unassigned tasks.
    inbox_visibility: str = "shared"
    agents_claim_unassigned: bool = True
    require_mfa: bool = False
    recording_retention_days: int | None = None
    message_retention_days: int | None = None

    model_config = {"from_attributes": True}


class OrgMeRead(OrgRead):
    """Org payload for tenant self-views — adds the effective entitlement map
    the web UI renders (AD-3: display only, never enforcement)."""

    entitlements: dict[str, bool]


class OrgUpdate(BaseModel):
    """Tenant-editable org fields. seat_limit is deliberately ABSENT — seats are
    billing policy, set only by platform staff via the internal orgs PATCH;
    tenant-writable seats would let any org raise its own cap for free."""

    name: str | None = Field(default=None, min_length=1, max_length=180)
    timezone: str | None = Field(default=None, max_length=80)
    auto_reply_enabled: bool | None = None
    business_hours_start: int | None = Field(default=None, ge=0, le=1439)
    business_hours_end: int | None = Field(default=None, ge=0, le=1439)
    business_days: str | None = Field(default=None, pattern=r"^[1-7]{0,7}$")
    auto_reply_message: str | None = Field(default=None, max_length=1000)
    lifecycle_stages: list[str] | None = Field(default=None, max_length=10)
    inbox_visibility: Literal["shared", "personal"] | None = None
    agents_claim_unassigned: bool | None = None
    require_mfa: bool | None = None
    recording_retention_days: int | None = Field(default=None, ge=1, le=3650)
    message_retention_days: int | None = Field(default=None, ge=1, le=3650)

    @field_validator("lifecycle_stages")
    @classmethod
    def _clean_stages(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        cleaned: list[str] = []
        for stage in v:
            slug = stage.strip().lower().replace(" ", "_")[:40]
            if slug and slug not in cleaned:
                cleaned.append(slug)
        if not cleaned:
            raise ValueError("at least one stage is required")
        return cleaned


class BulkInviteRow(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=180)
    role: str = Field(default="agent", pattern=r"^(admin|supervisor|agent|viewer)$")


class BulkInviteRowResult(BaseModel):
    email: str
    full_name: str
    success: bool
    token: str | None = None
    error: str | None = None


class BulkInviteResponse(BaseModel):
    invited: list[BulkInviteRowResult]
    failed: list[BulkInviteRowResult]


class BulkDeactivateRequest(BaseModel):
    member_ids: list[uuid.UUID] = Field(min_length=1)


class BulkDeactivateResponse(BaseModel):
    deactivated: int
