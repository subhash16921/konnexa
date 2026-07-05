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
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_platform_token,
    decode_platform_token,
    generate_url_token,
    hash_platform_password,
    verify_password,
)
from app.db.session import get_db
from app.models.identity import (
    Membership,
    Organization,
    PasswordToken,
    PlatformAuditLog,
    PlatformUser,
    User,
)
from app.schemas.auth import OrgRead
from app.services import email as email_service
from app.services import twilio_provisioning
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

    model_config = {"from_attributes": True}


class CreatePlatformUserRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=180)
    password: str = Field(min_length=10)
    platform_role: str = Field(default="sales", pattern=r"^(platform_admin|sales)$")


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
    if not user or not verify_password(payload.password, user.password_hash):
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
    payload: CreatePlatformUserRequest,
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
) -> list[PlatformUser]:
    return list(db.scalars(select(PlatformUser).order_by(PlatformUser.created_at)))


@router.post("/users", response_model=PlatformUserRead, status_code=201)
def create_platform_user(
    payload: CreatePlatformUserRequest,
    request: Request,
    current: PlatformUser = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PlatformUser:
    """Create a new platform staff member. Only platform_admins can do this."""
    existing = db.scalar(select(PlatformUser).where(PlatformUser.email == payload.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    new_user = PlatformUser(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_platform_password(payload.password),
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

    _audit(
        db,
        current,
        "create_platform_user",
        request,
        resource_type="platform_user",
        resource_id=str(new_user.id),
        meta={"email": payload.email, "role": payload.platform_role},
    )
    db.commit()
    db.refresh(new_user)
    return new_user


# ── Org management ─────────────────────────────────────────────────────────────


@router.get("/orgs", response_model=list[OrgSummary])
def list_orgs(
    current: PlatformUser = Depends(require_sales_or_admin),
    db: Session = Depends(get_db),
) -> list[OrgSummary]:
    """List organisations. Both sales and platform_admin see all orgs."""
    q = (
        select(Organization, func.count(Membership.id).label("member_count"))
        .outerjoin(
            Membership,
            (Membership.organization_id == Organization.id) & (Membership.status == "active"),
        )
        .group_by(Organization.id)
        .order_by(Organization.created_at.desc())
    )
    rows = db.execute(q).all()

    # Owner email + whether they've set a password yet (drives "Resend invite" in the UI).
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
    for field in ("name", "is_active", "seat_limit", "timezone"):
        val = getattr(payload, field)
        if val is not None:
            setattr(org, field, val)
            changes[field] = val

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
