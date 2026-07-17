from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.limiter import limiter
from app.core.security import (
    create_access_token,
    generate_url_token,
    hash_password,
    hash_url_token,
    verify_password,
)
from app.db.session import get_db
from app.models.identity import Invite, Membership, Organization, PasswordToken, User
from app.schemas.auth import (
    AcceptInviteRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    InviteDetails,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    SetPasswordDetails,
    SetPasswordRequest,
    TokenResponse,
)
from app.services import email as email_service
from app.services import twilio_provisioning
from app.services.entitlements import grant_trial_entitlements, invalidate_entitlements
from app.services.seeds import seed_org_defaults

log = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=201)
@limiter.limit("5/minute")
def register(
    request: Request,
    payload: RegisterRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Create a new organization with the first user as owner.

    Twilio subaccount provisioning is kicked off asynchronously (it calls an
    external API) so registration returns immediately. The org starts in
    twilio_status="pending" and the background task flips it to active/failed.
    """
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    # Self-serve orgs start on the fixed trial: 2 seats + trial entitlements
    # (payload.seat_limit is kept in the schema for API compat but ignored).
    org = Organization(name=payload.org_name, slug=payload.org_slug, seat_limit=2)
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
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

    # First user is always the org owner with full billing access
    membership = Membership(
        organization_id=org.id, user_id=user.id, role="owner", billing_access=True
    )
    db.add(membership)
    grant_trial_entitlements(db, org.id)
    seed_org_defaults(db, org.id)
    _schedule_provisioning(background_tasks, org)
    db.commit()
    # Bust any stale cached grants (e.g. a pre-registration deny snapshot).
    invalidate_entitlements(org.id)

    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role="owner")
    return TokenResponse(access_token=token)


def _schedule_provisioning(background_tasks: BackgroundTasks, org: Organization) -> None:
    """Mark the org pending and queue async subaccount provisioning.

    No-op (leaves status "unprovisioned") when Twilio isn't configured, so local
    dev and tests don't spawn background work against an unconfigured provider.
    Today this runs as an in-process background task; the unit of work
    (twilio_provisioning.run_provisioning) is self-contained so it can move to a
    Service Bus worker later without changing this call site.
    """
    if not twilio_provisioning.is_configured():
        log.info("Twilio not configured — skipping provisioning for org %s", org.id)
        return
    org.twilio_status = "provisioning"
    background_tasks.add_task(twilio_provisioning.run_provisioning, str(org.id))


@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute")
def login(request: Request, payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email))
    if not user or not user.password_hash:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    membership = db.scalar(
        select(Membership)
        .where(Membership.user_id == user.id, Membership.status == "active")
        .order_by(Membership.created_at)
    )
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="No active organization membership"
        )

    token = create_access_token(
        user_id=str(user.id), org_id=str(membership.organization_id), role=membership.role
    )
    return TokenResponse(access_token=token)


@router.get("/me", response_model=MeResponse)
def me(current: tuple = Depends(get_current_user)) -> MeResponse:
    user, membership = current
    return MeResponse(
        user_id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        organization_id=str(membership.organization_id),
        role=membership.role,
        billing_access=membership.billing_access,
    )


@router.post("/change-password", status_code=204)
@limiter.limit("10/minute")
def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Signed-in self-service password change — verifies the current password
    first (the in-app path; forgot-password remains for the locked-out case)."""
    user, _membership = current
    if not user.password_hash or not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect"
        )
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must differ from the current one",
        )
    user.password_hash = hash_password(payload.new_password)
    db.commit()


@router.post("/provision-twilio", status_code=202)
def retry_provision_twilio(
    background_tasks: BackgroundTasks,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Admin-only: (re)trigger Twilio subaccount provisioning for the caller's org.

    Used to recover an org stuck in twilio_status="failed", or to provision once
    Twilio credentials become available. Idempotent — a no-op if already active.
    """
    user, membership = current
    if membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")

    org = db.get(Organization, membership.organization_id)
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found")
    if org.twilio_subaccount_sid:
        return {"twilio_status": org.twilio_status, "detail": "Already provisioned"}
    if not twilio_provisioning.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Twilio is not configured",
        )

    org.twilio_status = "provisioning"
    db.commit()
    background_tasks.add_task(twilio_provisioning.run_provisioning, str(org.id))
    return {"twilio_status": "provisioning", "detail": "Provisioning started"}


@router.get("/invite", response_model=InviteDetails)
@limiter.limit("20/minute")
def get_invite(request: Request, token: str, db: Session = Depends(get_db)) -> InviteDetails:
    """Public: return invite details so the accept page can show workspace name and email."""
    invite = db.scalar(select(Invite).where(Invite.token_hash == hash_url_token(token)))
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")
    if invite.accepted_at:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite already used")
    if invite.expires_at.replace(tzinfo=UTC) < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite expired")

    org = db.get(Organization, invite.organization_id)
    return InviteDetails(
        invite_id=invite.id,
        org_name=org.name if org else "Unknown",
        email=invite.email,
        role=invite.role,
    )


@router.post("/accept-invite", response_model=TokenResponse)
@limiter.limit("10/minute")
def accept_invite(
    request: Request,
    payload: AcceptInviteRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Public: staff member sets their name + password and joins the org."""
    invite = db.scalar(select(Invite).where(Invite.token_hash == hash_url_token(payload.token)))
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")
    if invite.accepted_at:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite already used")
    if invite.expires_at.replace(tzinfo=UTC) < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite expired")

    existing = db.scalar(select(User).where(User.email == invite.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        email=invite.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    membership = Membership(
        organization_id=invite.organization_id, user_id=user.id, role=invite.role
    )
    db.add(membership)

    invite.accepted_at = datetime.now(UTC)
    db.commit()

    token = create_access_token(
        user_id=str(user.id), org_id=str(invite.organization_id), role=invite.role
    )
    return TokenResponse(access_token=token)


def _get_valid_password_token(db: Session, raw_token: str) -> PasswordToken:
    """Look up a password token by the hash of its raw value; 404/410 on failure."""
    pt = db.scalar(
        select(PasswordToken).where(PasswordToken.token_hash == hash_url_token(raw_token))
    )
    if not pt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    if pt.used_at:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Link already used")
    expires_at = pt.expires_at if pt.expires_at.tzinfo else pt.expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Link expired")
    return pt


@router.get("/set-password", response_model=SetPasswordDetails)
@limiter.limit("20/minute")
def get_set_password_details(
    request: Request, token: str, db: Session = Depends(get_db)
) -> SetPasswordDetails:
    """Public: return details so the set-password page can show who/which org."""
    pt = _get_valid_password_token(db, token)
    user = db.get(User, pt.user_id)
    org = db.get(Organization, pt.organization_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return SetPasswordDetails(
        email=user.email,
        full_name=user.full_name,
        org_name=org.name if org else "Unknown",
    )


@router.post("/set-password", response_model=TokenResponse)
@limiter.limit("10/minute")
def set_password(
    request: Request,
    payload: SetPasswordRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Public: user sets their password via a single-use link and is logged in."""
    pt = _get_valid_password_token(db, payload.token)
    user = db.get(User, pt.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")

    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.organization_id == pt.organization_id,
            Membership.status == "active",
        )
    )
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="No active organization membership"
        )

    user.password_hash = hash_password(payload.password)
    pt.used_at = datetime.now(UTC)
    db.commit()

    token = create_access_token(
        user_id=str(user.id), org_id=str(pt.organization_id), role=membership.role
    )
    return TokenResponse(access_token=token)


# Reset links are short-lived — unlike owner invites, the account already has
# a password, so the window for the emailed link should be tight.
_RESET_TTL_HOURS = 1


@router.post("/forgot-password")
@limiter.limit("5/minute")
def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    """Public: email a single-use reset link. Always returns the same response
    whether or not the account exists (no user enumeration)."""
    response = {"detail": "If the account exists, a reset link has been sent"}

    user = db.scalar(select(User).where(User.email == payload.email))
    if not user or not user.is_active:
        return response
    membership = db.scalar(
        select(Membership)
        .where(Membership.user_id == user.id, Membership.status == "active")
        .order_by(Membership.created_at)
    )
    if not membership:
        return response

    # One live reset link at a time — reusing the invite-token rules.
    db.execute(
        delete(PasswordToken).where(
            PasswordToken.user_id == user.id,
            PasswordToken.purpose == "password_reset",
            PasswordToken.used_at.is_(None),
        )
    )
    raw, token_hash = generate_url_token()
    db.add(
        PasswordToken(
            user_id=user.id,
            organization_id=membership.organization_id,
            token_hash=token_hash,
            purpose="password_reset",
            expires_at=datetime.now(UTC) + timedelta(hours=_RESET_TTL_HOURS),
        )
    )
    db.commit()

    background_tasks.add_task(
        email_service.send_password_reset,
        to=user.email,
        user_name=user.full_name,
        reset_url=f"{settings.web_base_url}/set-password?token={raw}",
    )
    return response
