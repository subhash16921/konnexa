"""Platform admin API — for Konnexa internal staff (sales team, admins).

Authentication uses a separate identity plane (platform_users table) with typed JWTs.
Platform tokens carry token_type="platform" and are rejected by all customer routes.

Roles:
  platform_admin — full access: list/create/update orgs, manage platform users
  sales          — restricted: create org only

Every mutating action writes to platform_audit_logs.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.passwords import validate_password_strength
from app.core.security import (
    create_platform_token,
    decode_platform_token,
    generate_url_token,
    hash_platform_password,
    hash_url_token,
    verify_password,
)
from app.db.session import get_db, set_org_context
from app.models.identity import (
    Membership,
    Organization,
    PasswordToken,
    PlatformAuditLog,
    PlatformPasswordToken,
    PlatformUser,
    User,
)
from app.schemas.auth import OrgRead
from app.services import email as email_service
from app.services import entitlements as entitlements_service
from app.services import twilio_provisioning
from app.services import usage as usage_service
from app.workers.service_bus import enqueue_workflow

log = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/platform", tags=["platform-admin"])


# ── Auth dependency ────────────────────────────────────────────────────────────


def _extract_platform_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )
    return authorization[7:]


def get_current_platform_user(
    token: str = Depends(_extract_platform_token),
    db: Session = Depends(get_db),
) -> PlatformUser:
    import uuid

    try:
        payload = decode_platform_token(token)
        user_id = payload["sub"]
    except (jwt.PyJWTError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired platform token",
        ) from exc

    user = db.get(PlatformUser, uuid.UUID(user_id))
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Platform user not found or inactive",
        )
    return user


def require_admin(current: PlatformUser = Depends(get_current_platform_user)) -> PlatformUser:
    if current.platform_role != "platform_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="platform_admin role required"
        )
    return current


def require_sales_or_admin(
    current: PlatformUser = Depends(get_current_platform_user),
) -> PlatformUser:
    if current.platform_role not in ("platform_admin", "sales"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="platform_admin or sales role required",
        )
    return current


# ── Audit helper ───────────────────────────────────────────────────────────────


def _audit(
    db: Session,
    actor: PlatformUser,
    action: str,
    request: Request,
    resource_type: str | None = None,
    resource_id: str | None = None,
    meta: dict | None = None,
) -> None:
    forwarded = request.headers.get("X-Forwarded-For")
    client_host = request.client.host if request.client else None
    ip = forwarded.split(",")[0].strip() if forwarded else client_host
    log_entry = PlatformAuditLog(
        actor_id=actor.id,
        actor_email=actor.email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        meta=meta,
        ip_address=ip,
    )
    db.add(log_entry)


# ── Schemas ────────────────────────────────────────────────────────────────────


class PlatformLoginRequest(BaseModel):
    email: EmailStr
    password: str


class PlatformTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    platform_role: str


class PlatformUserRead(BaseModel):
    id: UUID
    email: str
    full_name: str
    platform_role: str
    is_active: bool
    password_set: bool = True

    model_config = {"from_attributes": True}


def _user_read(u: PlatformUser) -> PlatformUserRead:
    return PlatformUserRead(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        platform_role=u.platform_role,
        is_active=u.is_active,
        password_set=u.password_hash is not None,
    )


class BootstrapRequest(BaseModel):
    """Bootstrap keeps a typed password — the first admin has no one to invite them."""

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=180)
    password: str = Field(min_length=10)

    _check_password = field_validator("password")(staticmethod(validate_password_strength))


class CreatePlatformUserRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=180)
    platform_role: str = Field(default="sales", pattern=r"^(platform_admin|sales)$")
    send_email: bool = True


class CreatePlatformUserResponse(BaseModel):
    user: PlatformUserRead
    invite_url: str
    email_sent: bool = False


class UpdatePlatformUserRequest(BaseModel):
    platform_role: str | None = Field(default=None, pattern=r"^(platform_admin|sales)$")
    is_active: bool | None = None


class PlatformForgotPasswordRequest(BaseModel):
    email: EmailStr


class PlatformSetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=120)
    password: str = Field(min_length=10)

    _check_password = field_validator("password")(staticmethod(validate_password_strength))


class CreateOrgRequest(BaseModel):
    org_name: str = Field(min_length=1, max_length=180)
    org_slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9-]+$")
    owner_full_name: str = Field(min_length=1, max_length=180)
    owner_email: EmailStr
    seat_limit: int = Field(default=10, ge=1, le=1000)
    timezone: str = Field(default="Asia/Kolkata", max_length=80)


class OrgWithOwner(BaseModel):
    org: OrgRead
    owner_email: str
    owner_user_id: str

    model_config = {"from_attributes": True}


class OrgSummary(BaseModel):
    id: str
    name: str
    slug: str
    is_active: bool
    twilio_status: str
    approval_status: str
    seat_limit: int
    member_count: int = 0
    owner_email: str | None = None
    owner_activated: bool = False  # owner has set their password

    model_config = {"from_attributes": True}


class UpdateOrgRequest(BaseModel):
    name: str | None = Field(default=None, max_length=180)
    is_active: bool | None = None
    seat_limit: int | None = Field(default=None, ge=1, le=1000)
    timezone: str | None = Field(default=None, max_length=80)
    dlt_entity_id: str | None = Field(default=None, max_length=40)
    # NULL = platform default (365). Staff-set per client policy.
    recording_retention_days: int | None = Field(default=None, ge=7, le=3650)


class ApproveOrgRequest(BaseModel):
    send_email: bool = True


class ApproveOrgResponse(BaseModel):
    org: OrgRead
    invite_url: str | None = None
    owner_email: str | None = None
    email_sent: bool = False


class ResendInviteRequest(BaseModel):
    send_email: bool = True


class ResendInviteResponse(BaseModel):
    invite_url: str
    owner_email: str
    email_sent: bool = False


# ── Platform auth ──────────────────────────────────────────────────────────────


@router.post("/login", response_model=PlatformTokenResponse)
def platform_login(
    payload: PlatformLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PlatformTokenResponse:
    """Login for Konnexa internal staff. Returns a typed 4-hour platform JWT."""
    user = db.scalar(select(PlatformUser).where(PlatformUser.email == payload.email))
    if (
        not user
        or not user.password_hash
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account inactive")

    from datetime import UTC, datetime

    user.last_login_at = datetime.now(UTC)
    _audit(db, user, "login", request)
    db.commit()

    token = create_platform_token(user_id=str(user.id), role=user.platform_role, email=user.email)
    return PlatformTokenResponse(access_token=token, platform_role=user.platform_role)


@router.get("/me", response_model=PlatformUserRead)
def platform_me(current: PlatformUser = Depends(get_current_platform_user)) -> PlatformUser:
    return current


@router.post("/bootstrap", response_model=PlatformUserRead, status_code=201)
def bootstrap_platform_admin(
    payload: BootstrapRequest,
    x_internal_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> PlatformUser:
    """Create the very first platform_admin. Blocked once any platform admin exists.
    Protected by X-Internal-Key (INTERNAL_ADMIN_KEY env var). One-time use only."""
    import os

    expected = os.environ.get("INTERNAL_ADMIN_KEY", "")
    if not expected or x_internal_key != expected:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid key")

    existing = db.scalar(select(PlatformUser).where(PlatformUser.platform_role == "platform_admin"))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A platform admin already exists — use the /users endpoint to add more",
        )

    user = PlatformUser(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_platform_password(payload.password),
        platform_role="platform_admin",
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already exists"
        ) from exc

    log.info("Bootstrap: first platform_admin created: %s", user.email)
    return user


# ── Platform user management (platform_admin only) ─────────────────────────────


@router.get("/users", response_model=list[PlatformUserRead])
def list_platform_users(
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[PlatformUserRead]:
    users = db.scalars(select(PlatformUser).order_by(PlatformUser.created_at))
    return [_user_read(u) for u in users]


# Staff invite links: 72h like owner invites; resets are 1h.
_STAFF_INVITE_TTL_HOURS = 72
_STAFF_RESET_TTL_HOURS = 1


def _issue_staff_token(db: Session, staff: PlatformUser, purpose: str, ttl_hours: int) -> str:
    """Rotate the staff member's token for `purpose` and return the raw set-password URL."""
    db.execute(
        delete(PlatformPasswordToken).where(
            PlatformPasswordToken.platform_user_id == staff.id,
            PlatformPasswordToken.purpose == purpose,
            PlatformPasswordToken.used_at.is_(None),
        )
    )
    raw, token_hash = generate_url_token()
    db.add(
        PlatformPasswordToken(
            platform_user_id=staff.id,
            token_hash=token_hash,
            purpose=purpose,
            expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
        )
    )
    return f"{settings.web_base_url}/platform-admin/set-password?token={raw}"


def _get_valid_staff_token(db: Session, raw_token: str) -> PlatformPasswordToken:
    pt = db.scalar(
        select(PlatformPasswordToken).where(
            PlatformPasswordToken.token_hash == hash_url_token(raw_token)
        )
    )
    if not pt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    if pt.used_at:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Link already used")
    expires_at = pt.expires_at if pt.expires_at.tzinfo else pt.expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Link expired")
    return pt


@router.post("/users", response_model=CreatePlatformUserResponse, status_code=201)
def create_platform_user(
    payload: CreatePlatformUserRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CreatePlatformUserResponse:
    """Create a platform staff member. They set their own password via a
    single-use invite link — the admin never knows any staff credential."""
    existing = db.scalar(select(PlatformUser).where(PlatformUser.email == payload.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    new_user = PlatformUser(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=None,
        platform_role=payload.platform_role,
    )
    db.add(new_user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        ) from exc

    invite_url = _issue_staff_token(db, new_user, "staff_invite", _STAFF_INVITE_TTL_HOURS)

    _audit(
        db,
        current,
        "create_platform_user",
        request,
        resource_type="platform_user",
        resource_id=str(new_user.id),
        meta={
            "email": payload.email,
            "role": payload.platform_role,
            "send_email": payload.send_email,
        },
    )
    db.commit()
    db.refresh(new_user)

    email_sent = False
    if payload.send_email:
        background_tasks.add_task(
            email_service.send_platform_invite,
            to=new_user.email,
            staff_name=new_user.full_name,
            invite_url=invite_url,
        )
        email_sent = True

    return CreatePlatformUserResponse(
        user=_user_read(new_user), invite_url=invite_url, email_sent=email_sent
    )


@router.post("/users/{user_id}/resend-invite", response_model=CreatePlatformUserResponse)
def resend_staff_invite(
    user_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CreatePlatformUserResponse:
    """Rotate a not-yet-activated staff member's invite link."""
    staff = db.get(PlatformUser, user_id)
    if not staff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if staff.password_hash is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="User has already set their password"
        )

    invite_url = _issue_staff_token(db, staff, "staff_invite", _STAFF_INVITE_TTL_HOURS)
    _audit(
        db,
        current,
        "resend_staff_invite",
        request,
        resource_type="platform_user",
        resource_id=str(staff.id),
        meta={"email": staff.email},
    )
    db.commit()

    background_tasks.add_task(
        email_service.send_platform_invite,
        to=staff.email,
        staff_name=staff.full_name,
        invite_url=invite_url,
    )
    return CreatePlatformUserResponse(
        user=_user_read(staff), invite_url=invite_url, email_sent=True
    )


@router.patch("/users/{user_id}", response_model=PlatformUserRead)
def update_platform_user(
    user_id: UUID,
    payload: UpdatePlatformUserRequest,
    request: Request,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PlatformUserRead:
    """Change a staff member's role or active status. Admins cannot modify
    themselves — prevents locking the last admin out or self-demotion."""
    if user_id == current.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot modify your own account"
        )
    staff = db.get(PlatformUser, user_id)
    if not staff:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    changes: dict = {}
    if payload.platform_role is not None:
        staff.platform_role = payload.platform_role
        changes["platform_role"] = payload.platform_role
    if payload.is_active is not None:
        staff.is_active = payload.is_active
        changes["is_active"] = payload.is_active

    _audit(
        db,
        current,
        "update_platform_user",
        request,
        resource_type="platform_user",
        resource_id=str(staff.id),
        meta={"email": staff.email, **changes},
    )
    db.commit()
    db.refresh(staff)
    return _user_read(staff)


# ── Staff set-password / forgot-password (public, token-gated) ─────────────────


@router.get("/set-password")
def get_staff_set_password_details(token: str, db: Session = Depends(get_db)) -> dict:
    """Public: details for the staff set-password page."""
    pt = _get_valid_staff_token(db, token)
    staff = db.get(PlatformUser, pt.platform_user_id)
    if not staff or not staff.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return {"email": staff.email, "full_name": staff.full_name}


@router.post("/set-password", response_model=PlatformTokenResponse)
def staff_set_password(
    payload: PlatformSetPasswordRequest,
    db: Session = Depends(get_db),
) -> PlatformTokenResponse:
    """Public: staff member sets their password via a single-use link and is
    signed straight into the portal."""
    pt = _get_valid_staff_token(db, payload.token)
    staff = db.get(PlatformUser, pt.platform_user_id)
    if not staff or not staff.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")

    staff.password_hash = hash_platform_password(payload.password)
    pt.used_at = datetime.now(UTC)
    db.commit()

    token = create_platform_token(
        user_id=str(staff.id), role=staff.platform_role, email=staff.email
    )
    return PlatformTokenResponse(access_token=token, platform_role=staff.platform_role)


@router.post("/forgot-password")
def staff_forgot_password(
    payload: PlatformForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    """Public: email a 1-hour staff reset link. Uniform response — no enumeration."""
    response = {"detail": "If the account exists, a reset link has been sent"}
    staff = db.scalar(select(PlatformUser).where(PlatformUser.email == payload.email))
    if not staff or not staff.is_active:
        return response

    reset_url = _issue_staff_token(db, staff, "password_reset", _STAFF_RESET_TTL_HOURS)
    db.commit()

    background_tasks.add_task(
        email_service.send_platform_password_reset,
        to=staff.email,
        staff_name=staff.full_name,
        reset_url=reset_url,
    )
    return response


# ── Org management ─────────────────────────────────────────────────────────────


class OrgListResponse(BaseModel):
    items: list[OrgSummary]
    total: int
    page: int
    page_size: int


def _org_summaries(db: Session, rows) -> list[OrgSummary]:
    owner_rows = db.execute(
        select(Membership.organization_id, User.email, User.password_hash)
        .join(User, User.id == Membership.user_id)
        .where(Membership.role == "owner")
    ).all()
    owners = {org_id: (email, pwd is not None) for org_id, email, pwd in owner_rows}
    return [
        OrgSummary(
            id=str(org.id),
            name=org.name,
            slug=org.slug,
            is_active=org.is_active,
            twilio_status=org.twilio_status,
            approval_status=org.approval_status,
            seat_limit=org.seat_limit,
            member_count=count,
            owner_email=owners.get(org.id, (None, False))[0],
            owner_activated=owners.get(org.id, (None, False))[1],
        )
        for org, count in rows
    ]


@router.get("/orgs", response_model=OrgListResponse)
def list_orgs(
    q: str | None = None,
    approval_status: str | None = None,
    twilio_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> OrgListResponse:
    """Paginated org search. Both sales and platform_admin see all orgs."""
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    filters = []
    if q:
        like = f"%{q.strip()}%"
        filters.append(Organization.name.ilike(like) | Organization.slug.ilike(like))
    if approval_status:
        filters.append(Organization.approval_status == approval_status)
    if twilio_status:
        filters.append(Organization.twilio_status == twilio_status)

    total = db.scalar(select(func.count(Organization.id)).where(*filters)) or 0
    stmt = (
        select(Organization, func.count(Membership.id).label("member_count"))
        .outerjoin(
            Membership,
            (Membership.organization_id == Organization.id) & (Membership.status == "active"),
        )
        .where(*filters)
        .group_by(Organization.id)
        .order_by(Organization.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = db.execute(stmt).all()
    return OrgListResponse(
        items=_org_summaries(db, rows), total=total, page=page, page_size=page_size
    )


class OrgDetail(BaseModel):
    id: str
    name: str
    slug: str
    timezone: str
    is_active: bool
    seat_limit: int
    approval_status: str
    twilio_status: str
    twilio_subaccount_sid: str | None = None
    twilio_last_error: str | None = None
    dlt_entity_id: str | None = None
    recording_retention_days: int | None = None
    created_at: str
    member_count: int = 0
    owner_email: str | None = None
    owner_name: str | None = None
    owner_activated: bool = False


class OrgMemberRead(BaseModel):
    email: str
    full_name: str
    role: str
    status: str
    availability_status: str
    joined_at: str


class AuditEntryRead(BaseModel):
    id: str
    actor_email: str
    action: str
    resource_type: str | None = None
    resource_id: str | None = None
    meta: dict | None = None
    ip_address: str | None = None
    created_at: str


def _org_or_404(db: Session, org_id: str) -> Organization:
    import uuid as _uuid

    try:
        uid = _uuid.UUID(org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid org ID"
        ) from exc
    org = db.get(Organization, uid)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Org not found")
    return org


@router.get("/orgs/{org_id}", response_model=OrgDetail)
def get_org_detail(
    org_id: str,
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> OrgDetail:
    org = _org_or_404(db, org_id)
    member_count = (
        db.scalar(
            select(func.count(Membership.id)).where(
                Membership.organization_id == org.id, Membership.status == "active"
            )
        )
        or 0
    )
    owner = _get_org_owner(db, org.id)
    return OrgDetail(
        id=str(org.id),
        name=org.name,
        slug=org.slug,
        timezone=org.timezone,
        is_active=org.is_active,
        seat_limit=org.seat_limit,
        approval_status=org.approval_status,
        twilio_status=org.twilio_status,
        twilio_subaccount_sid=org.twilio_subaccount_sid,
        twilio_last_error=org.twilio_last_error,
        dlt_entity_id=org.dlt_entity_id,
        recording_retention_days=org.recording_retention_days,
        created_at=org.created_at.isoformat(),
        member_count=member_count,
        owner_email=owner.email if owner else None,
        owner_name=owner.full_name if owner else None,
        owner_activated=bool(owner and owner.password_hash is not None),
    )


@router.get("/orgs/{org_id}/members", response_model=list[OrgMemberRead])
def list_org_members(
    org_id: str,
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> list[OrgMemberRead]:
    org = _org_or_404(db, org_id)
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == org.id)
        .order_by(Membership.created_at)
    ).all()
    return [
        OrgMemberRead(
            email=user.email,
            full_name=user.full_name,
            role=m.role,
            status=m.status,
            availability_status=m.availability_status,
            joined_at=m.created_at.isoformat(),
        )
        for m, user in rows
    ]


@router.get("/orgs/{org_id}/audit", response_model=list[AuditEntryRead])
def org_audit_trail(
    org_id: str,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AuditEntryRead]:
    """Audit events targeting this org. platform_admin only."""
    org = _org_or_404(db, org_id)
    rows = db.scalars(
        select(PlatformAuditLog)
        .where(
            PlatformAuditLog.resource_type == "organization",
            PlatformAuditLog.resource_id == str(org.id),
        )
        .order_by(PlatformAuditLog.created_at.desc())
        .limit(100)
    )
    return [
        AuditEntryRead(
            id=str(a.id),
            actor_email=a.actor_email,
            action=a.action,
            resource_type=a.resource_type,
            resource_id=a.resource_id,
            meta=a.meta,
            ip_address=a.ip_address,
            created_at=a.created_at.isoformat(),
        )
        for a in rows
    ]


class EntitlementRead(BaseModel):
    service: str
    granted: bool
    effective: bool
    effective_at: datetime | None
    expires_at: datetime | None


class EntitlementsPatchRequest(BaseModel):
    changes: dict[str, bool] = Field(min_length=1)

    @field_validator("changes")
    @classmethod
    def _known_services(cls, v: dict[str, bool]) -> dict[str, bool]:
        unknown = set(v) - entitlements_service.SERVICES
        if unknown:
            raise ValueError(f"unknown services: {sorted(unknown)}")
        return v


@router.get("/orgs/{org_id}/entitlements", response_model=list[EntitlementRead])
def get_org_entitlements(
    org_id: str,
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    """All seven services with granted/effective state and dates. Staff-readable."""
    org = _org_or_404(db, org_id)
    return entitlements_service.entitlement_panel(db, org.id)


@router.patch("/orgs/{org_id}/entitlements", response_model=list[EntitlementRead])
def update_org_entitlements(
    org_id: str,
    payload: EntitlementsPatchRequest,
    request: Request,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Grant/revoke services for an org. platform_admin only; audited; takes effect
    on the org's next action (cache invalidated after commit)."""
    org = _org_or_404(db, org_id)
    before_after = entitlements_service.set_entitlements(db, org.id, payload.changes)
    _audit(
        db,
        current,
        "update_entitlements",
        request,
        resource_type="organization",
        resource_id=str(org.id),
        meta={"changes": before_after},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        # Two admins granting the same absent service race on the unique constraint.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Entitlements changed concurrently — reload and retry",
        ) from exc
    # Post-commit so a failed commit can't leave the cache empty over uncommitted state.
    entitlements_service.invalidate_entitlements(org.id)
    return entitlements_service.entitlement_panel(db, org.id)


class AIUsagePeriodRead(BaseModel):
    stt_minutes: float
    tokens: int
    cost_inr: float


class UsagePeriod(BaseModel):
    messages: dict[str, dict[str, int]]
    call_minutes: dict[str, float]
    ai: AIUsagePeriodRead


class OrgUsageRead(BaseModel):
    generated_at: datetime
    active_seats: int
    mtd: UsagePeriod
    last_month: UsagePeriod


@router.get("/orgs/{org_id}/usage", response_model=OrgUsageRead)
def get_org_usage(
    org_id: str,
    refresh: bool = False,
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> dict:
    """MTD + last-month message/call/seat counters for invoicing (FR-17, AD-9).
    Served from a daily Redis rollup; ?refresh=true recomputes."""
    org = _org_or_404(db, org_id)
    # Staff tokens carry no org claim, so the RLS GUC is empty and the
    # messages/calls/ai_usage policies would hide every row. Staff is
    # explicitly inspecting THIS org — scope the transaction to it.
    set_org_context(db, org.id)
    return usage_service.org_usage_summary(db, org.id, refresh=refresh)


@router.post("/orgs/{org_id}/provision-retry", response_model=OrgRead)
def retry_org_provisioning(
    org_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Organization:
    """Re-trigger Twilio provisioning for an approved org stuck in failed or
    unprovisioned state. platform_admin only."""
    org = _org_or_404(db, org_id)
    if org.approval_status != "approved":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Org is not approved yet")
    if org.twilio_subaccount_sid and org.twilio_status == "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Org is already provisioned"
        )
    if not twilio_provisioning.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Twilio is not configured"
        )

    org.twilio_status = "provisioning"
    _audit(
        db,
        current,
        "retry_provisioning",
        request,
        resource_type="organization",
        resource_id=str(org.id),
        meta={"org_name": org.name},
    )
    db.commit()
    db.refresh(org)

    if settings.azure_service_bus_namespace or settings.azure_service_bus_connection_string:
        enqueue_workflow({"type": "org_provision", "org_id": str(org.id)})
    else:
        background_tasks.add_task(twilio_provisioning.run_provisioning, str(org.id))
    return org


# ── Audit log viewer + dashboard stats ─────────────────────────────────────────


class AuditListResponse(BaseModel):
    items: list[AuditEntryRead]
    total: int
    page: int
    page_size: int


@router.get("/audit", response_model=AuditListResponse)
def list_audit_log(
    actor: str | None = None,
    action: str | None = None,
    page: int = 1,
    page_size: int = 50,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AuditListResponse:
    """Paginated audit trail across the whole platform. platform_admin only."""
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)

    filters = []
    if actor:
        filters.append(PlatformAuditLog.actor_email.ilike(f"%{actor.strip()}%"))
    if action:
        filters.append(PlatformAuditLog.action == action)

    total = db.scalar(select(func.count(PlatformAuditLog.id)).where(*filters)) or 0
    rows = db.scalars(
        select(PlatformAuditLog)
        .where(*filters)
        .order_by(PlatformAuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [
        AuditEntryRead(
            id=str(a.id),
            actor_email=a.actor_email,
            action=a.action,
            resource_type=a.resource_type,
            resource_id=a.resource_id,
            meta=a.meta,
            ip_address=a.ip_address,
            created_at=a.created_at.isoformat(),
        )
        for a in rows
    ]
    return AuditListResponse(items=items, total=total, page=page, page_size=page_size)


class PlatformStats(BaseModel):
    total_orgs: int
    pending_approvals: int
    provisioning_failed: int
    owners_pending_activation: int
    active_staff: int


@router.get("/stats", response_model=PlatformStats)
def platform_stats(
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> PlatformStats:
    """Headline numbers for the platform dashboard."""
    total_orgs = db.scalar(select(func.count(Organization.id))) or 0
    pending = (
        db.scalar(
            select(func.count(Organization.id)).where(Organization.approval_status == "pending")
        )
        or 0
    )
    failed = (
        db.scalar(select(func.count(Organization.id)).where(Organization.twilio_status == "failed"))
        or 0
    )
    owners_pending = (
        db.scalar(
            select(func.count(Membership.id))
            .select_from(Membership)
            .join(User, User.id == Membership.user_id)
            .join(Organization, Organization.id == Membership.organization_id)
            .where(
                Membership.role == "owner",
                User.password_hash.is_(None),
                Organization.approval_status == "approved",
            )
        )
        or 0
    )
    staff = (
        db.scalar(select(func.count(PlatformUser.id)).where(PlatformUser.is_active.is_(True))) or 0
    )
    return PlatformStats(
        total_orgs=total_orgs,
        pending_approvals=pending,
        provisioning_failed=failed,
        owners_pending_activation=owners_pending,
        active_staff=staff,
    )


@router.post("/orgs", response_model=OrgWithOwner, status_code=201)
def create_org(
    payload: CreateOrgRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> OrgWithOwner:
    """Create a new tenant organisation. Available to sales and platform_admin roles.

    The owner account is created without a password — they receive a single-use
    invite link (on approval) to set their own. No staff member ever knows or
    transmits a customer credential.
    """
    existing_user = db.scalar(select(User).where(User.email == payload.owner_email))
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Owner email already registered"
        )

    org = Organization(
        name=payload.org_name,
        slug=payload.org_slug,
        seat_limit=payload.seat_limit,
        timezone=payload.timezone,
        created_by_platform_user_id=current.id,
    )
    user = User(
        email=payload.owner_email,
        full_name=payload.owner_full_name,
        password_hash=None,
    )
    db.add(org)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Org slug already taken"
        ) from exc

    membership = Membership(
        organization_id=org.id, user_id=user.id, role="owner", billing_access=True
    )
    db.add(membership)

    # FR-15: every new org gets editable copies of the sales content pack.
    from app.services.seeds import seed_org_defaults

    seed_org_defaults(db, org.id)

    # Org starts in "pending" — Twilio provisioning only begins after owner approval.
    org.approval_status = "pending"

    _audit(
        db,
        current,
        "create_org",
        request,
        resource_type="organization",
        resource_id=str(org.id),
        meta={
            "org_name": payload.org_name,
            "org_slug": payload.org_slug,
            "owner_email": payload.owner_email,
        },
    )

    db.commit()
    db.refresh(org)

    background_tasks.add_task(
        email_service.send_org_approval_request,
        org_name=org.name,
        org_slug=org.slug,
        org_id=str(org.id),
        owner_email=user.email,
        submitted_by=current.email,
    )

    return OrgWithOwner(
        org=OrgRead.model_validate(org),
        owner_email=user.email,
        owner_user_id=str(user.id),
    )


# Owner invite links are single-use and expire after 72 hours.
_INVITE_TTL_HOURS = 72


def _get_org_owner(db: Session, org_id) -> User | None:
    membership = db.scalar(
        select(Membership).where(Membership.organization_id == org_id, Membership.role == "owner")
    )
    return db.get(User, membership.user_id) if membership else None


def _issue_owner_invite(db: Session, org: Organization, owner: User) -> str:
    """Rotate the owner's invite token and return the set-password URL.

    Any previous unused owner_invite tokens for this user are removed so exactly
    one link is live at a time. Only the sha256 hash is stored.
    """
    db.execute(
        delete(PasswordToken).where(
            PasswordToken.user_id == owner.id,
            PasswordToken.purpose == "owner_invite",
            PasswordToken.used_at.is_(None),
        )
    )
    raw, token_hash = generate_url_token()
    db.add(
        PasswordToken(
            user_id=owner.id,
            organization_id=org.id,
            token_hash=token_hash,
            purpose="owner_invite",
            expires_at=datetime.now(UTC) + timedelta(hours=_INVITE_TTL_HOURS),
        )
    )
    return f"{settings.web_base_url}/set-password?token={raw}"


@router.post("/orgs/{org_id}/approve", response_model=ApproveOrgResponse)
def approve_org(
    org_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    payload: ApproveOrgRequest | None = None,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ApproveOrgResponse:
    """Approve a pending org, trigger Twilio provisioning, and issue the owner's
    set-password invite link. platform_admin only.

    Emails the invite to the owner unless send_email=false; the link is always
    returned so the admin can copy and share it manually (e.g. no email yet).
    """
    import uuid as _uuid

    try:
        uid = _uuid.UUID(org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid org ID"
        ) from exc

    org = db.get(Organization, uid)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Org not found")
    if org.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Org is already '{org.approval_status}'",
        )

    org.approval_status = "approved"

    if twilio_provisioning.is_configured():
        org.twilio_status = "provisioning"
        if settings.azure_service_bus_namespace or settings.azure_service_bus_connection_string:
            enqueue_workflow({"type": "org_provision", "org_id": str(org.id)})
        else:
            # Local dev: no Service Bus — run inline as a background task
            background_tasks.add_task(twilio_provisioning.run_provisioning, str(org.id))

    send_email = payload.send_email if payload else True
    owner = _get_org_owner(db, org.id)
    invite_url = _issue_owner_invite(db, org, owner) if owner else None

    _audit(
        db,
        current,
        "approve_org",
        request,
        resource_type="organization",
        resource_id=org_id,
        meta={"org_name": org.name, "send_email": send_email},
    )
    db.commit()
    db.refresh(org)

    email_sent = False
    if send_email and owner and invite_url:
        background_tasks.add_task(
            email_service.send_owner_invite,
            to=owner.email,
            owner_name=owner.full_name,
            org_name=org.name,
            invite_url=invite_url,
        )
        email_sent = True

    return ApproveOrgResponse(
        org=OrgRead.model_validate(org),
        invite_url=invite_url,
        owner_email=owner.email if owner else None,
        email_sent=email_sent,
    )


@router.post("/orgs/{org_id}/resend-invite", response_model=ResendInviteResponse)
def resend_owner_invite(
    org_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    payload: ResendInviteRequest | None = None,
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> ResendInviteResponse:
    """Rotate the owner's invite link for an approved org whose owner hasn't set
    a password yet. The previous link stops working immediately."""
    import uuid as _uuid

    try:
        uid = _uuid.UUID(org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid org ID"
        ) from exc

    org = db.get(Organization, uid)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Org not found")
    if org.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Org is '{org.approval_status}' — invites are issued on approval",
        )

    owner = _get_org_owner(db, org.id)
    if not owner:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Org has no owner")
    if owner.password_hash is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Owner has already set their password",
        )

    invite_url = _issue_owner_invite(db, org, owner)

    send_email = payload.send_email if payload else True
    _audit(
        db,
        current,
        "resend_owner_invite",
        request,
        resource_type="organization",
        resource_id=org_id,
        meta={"org_name": org.name, "owner_email": owner.email, "send_email": send_email},
    )
    db.commit()

    email_sent = False
    if send_email:
        background_tasks.add_task(
            email_service.send_owner_invite,
            to=owner.email,
            owner_name=owner.full_name,
            org_name=org.name,
            invite_url=invite_url,
        )
        email_sent = True

    return ResendInviteResponse(
        invite_url=invite_url, owner_email=owner.email, email_sent=email_sent
    )


@router.post("/orgs/{org_id}/reject", response_model=OrgRead)
def reject_org(
    org_id: str,
    request: Request,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Organization:
    """Reject a pending org. platform_admin only."""
    import uuid as _uuid

    try:
        uid = _uuid.UUID(org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid org ID"
        ) from exc

    org = db.get(Organization, uid)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Org not found")
    if org.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Org is already '{org.approval_status}'",
        )

    org.approval_status = "rejected"

    owner_email = ""
    membership = db.scalar(
        select(Membership).where(Membership.organization_id == org.id, Membership.role == "owner")
    )
    if membership:
        owner = db.get(User, membership.user_id)
        owner_email = owner.email if owner else ""

    _audit(
        db,
        current,
        "reject_org",
        request,
        resource_type="organization",
        resource_id=org_id,
        meta={"org_name": org.name},
    )
    db.commit()
    db.refresh(org)

    email_service.send_org_rejected(org_name=org.name, owner_email=owner_email)
    return org


@router.patch("/orgs/{org_id}", response_model=OrgRead)
def update_org(
    org_id: str,
    payload: UpdateOrgRequest,
    request: Request,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Organization:
    """Toggle org active status, update seat_limit, name, or timezone. platform_admin only."""
    import uuid as _uuid

    try:
        uid = _uuid.UUID(org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid org ID"
        ) from exc

    org = db.get(Organization, uid)
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Org not found")

    changes: dict = {}
    provided = payload.model_dump(exclude_unset=True)
    for field in ("name", "is_active", "seat_limit", "timezone", "dlt_entity_id"):
        val = getattr(payload, field)
        if val is not None:
            setattr(org, field, val)
            changes[field] = val
    # recording_retention_days honours an explicit null = "reset to platform
    # default" (the other fields keep the non-null guard so a stray null never
    # blanks the org name/timezone).
    if "recording_retention_days" in provided:
        org.recording_retention_days = provided["recording_retention_days"]
        changes["recording_retention_days"] = provided["recording_retention_days"]

    _audit(
        db,
        current,
        "update_org",
        request,
        resource_type="organization",
        resource_id=org_id,
        meta=changes,
    )
    db.commit()
    db.refresh(org)
    return org
