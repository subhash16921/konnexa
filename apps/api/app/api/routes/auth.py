from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models.identity import Invite, Membership, Organization, User
from app.schemas.auth import (
    AcceptInviteRequest,
    InviteDetails,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Create a new organization with the first admin user."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    org = Organization(name=payload.org_name, slug=payload.org_slug, seat_limit=payload.seat_limit)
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

    membership = Membership(organization_id=org.id, user_id=user.id, role="admin")
    db.add(membership)
    db.commit()

    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role="admin")
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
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
    )


@router.get("/invite", response_model=InviteDetails)
def get_invite(token: str, db: Session = Depends(get_db)) -> InviteDetails:
    """Public: return invite details so the accept page can show clinic name and email."""
    invite = db.scalar(select(Invite).where(Invite.token == token))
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
def accept_invite(payload: AcceptInviteRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Public: staff member sets their name + password and joins the org."""
    invite = db.scalar(select(Invite).where(Invite.token == payload.token))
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
