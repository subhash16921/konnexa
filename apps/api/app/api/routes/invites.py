from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.permissions import ROLE_HIERARCHY
from app.core.security import generate_url_token
from app.db.session import get_db
from app.models.identity import Invite, Membership
from app.schemas.auth import (
    BulkInviteResponse,
    BulkInviteRow,
    BulkInviteRowResult,
    InviteCreate,
    InviteRead,
)

router = APIRouter(prefix="/invites", tags=["invites"])


def _active_seat_count(db: Session, org_id: uuid.UUID) -> int:
    """Count active members + pending (non-expired, non-accepted) invites."""
    members = (
        db.scalar(
            select(func.count()).where(
                Membership.organization_id == org_id,
                Membership.status == "active",
            )
        )
        or 0
    )
    pending = (
        db.scalar(
            select(func.count()).where(
                Invite.organization_id == org_id,
                Invite.accepted_at.is_(None),
                Invite.expires_at > datetime.now(UTC),
            )
        )
        or 0
    )
    return members + pending


@router.get("", response_model=list[InviteRead])
def list_invites(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Invite]:
    _, membership = current
    if membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")
    invites = db.scalars(
        select(Invite)
        .where(Invite.organization_id == membership.organization_id)
        .order_by(Invite.created_at.desc())
    ).all()
    return list(invites)


@router.post("", response_model=InviteRead, status_code=201)
def create_invite(
    payload: InviteCreate,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InviteRead:
    user, membership = current
    if membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")

    # Anti-escalation: cannot invite at a rank higher than your own
    caller_rank = ROLE_HIERARCHY.get(membership.role, 0)
    invite_rank = ROLE_HIERARCHY.get(payload.role, 0)
    if invite_rank >= caller_rank:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Cannot invite someone at or above your own role ('{membership.role}')",
        )

    from app.models.identity import Organization

    org = db.get(Organization, membership.organization_id)

    seat_count = _active_seat_count(db, membership.organization_id)
    if seat_count >= org.seat_limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Seat limit reached ({org.seat_limit} seats). Upgrade to invite more members.",
        )

    existing = db.scalar(
        select(Invite).where(
            Invite.organization_id == membership.organization_id,
            Invite.email == payload.email,
            Invite.accepted_at.is_(None),
            Invite.expires_at > datetime.now(UTC),
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending invite already exists for this email.",
        )

    raw_token, token_hash = generate_url_token()
    invite = Invite(
        organization_id=membership.organization_id,
        invited_by_user_id=user.id,
        email=payload.email,
        role=payload.role,
        token_hash=token_hash,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    # The raw token appears only in this response — it is stored hashed.
    return InviteRead(
        id=invite.id,
        token=raw_token,
        email=invite.email,
        role=invite.role,
        expires_at=invite.expires_at,
        accepted_at=invite.accepted_at,
    )


@router.post("/bulk", response_model=BulkInviteResponse, status_code=201)
def bulk_invite(
    rows: list[BulkInviteRow],
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BulkInviteResponse:
    """Create invites for multiple members at once (CSV import). Owner/admin only."""
    user, membership = current
    if membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="No rows provided"
        )

    from app.models.identity import Organization

    org = db.get(Organization, membership.organization_id)
    caller_rank = ROLE_HIERARCHY.get(membership.role, 0)

    invited: list[BulkInviteRowResult] = []
    failed: list[BulkInviteRowResult] = []

    for row in rows:
        # Re-check after each flush — _active_seat_count picks up pending invites
        # created earlier in this loop because flush() makes them visible to the session.
        seat_count = _active_seat_count(db, membership.organization_id)
        if seat_count >= org.seat_limit:
            failed.append(
                BulkInviteRowResult(
                    email=row.email,
                    full_name=row.full_name,
                    success=False,
                    error="Seat limit reached",
                )
            )
            continue

        invite_rank = ROLE_HIERARCHY.get(row.role, 0)
        if invite_rank >= caller_rank:
            failed.append(
                BulkInviteRowResult(
                    email=row.email,
                    full_name=row.full_name,
                    success=False,
                    error=f"Cannot invite at or above your own role ('{membership.role}')",
                )
            )
            continue

        existing = db.scalar(
            select(Invite).where(
                Invite.organization_id == membership.organization_id,
                Invite.email == row.email,
                Invite.accepted_at.is_(None),
                Invite.expires_at > datetime.now(UTC),
            )
        )
        if existing:
            failed.append(
                BulkInviteRowResult(
                    email=row.email,
                    full_name=row.full_name,
                    success=False,
                    error="Pending invite already exists",
                )
            )
            continue

        raw_token, token_hash = generate_url_token()
        invite = Invite(
            organization_id=membership.organization_id,
            invited_by_user_id=user.id,
            email=row.email,
            role=row.role,
            token_hash=token_hash,
        )
        db.add(invite)
        db.flush()
        invited.append(
            BulkInviteRowResult(
                email=row.email,
                full_name=row.full_name,
                success=True,
                token=raw_token,
            )
        )

    db.commit()
    return BulkInviteResponse(invited=invited, failed=failed)


@router.delete("/{invite_id}", status_code=204)
def revoke_invite(
    invite_id: uuid.UUID,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _, membership = current
    if membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")

    invite = db.scalar(
        select(Invite).where(
            Invite.id == invite_id,
            Invite.organization_id == membership.organization_id,
        )
    )
    if not invite:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")

    db.delete(invite)
    db.commit()
