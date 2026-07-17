from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.audit_logs import write_audit_log
from app.core.permissions import ROLE_HIERARCHY
from app.db.session import get_db
from app.models.identity import Membership, User
from app.schemas.auth import BulkDeactivateRequest, BulkDeactivateResponse, MemberRead, MemberUpdate

router = APIRouter(prefix="/members", tags=["members"])


def _member_read(m: Membership, u: User) -> MemberRead:
    return MemberRead(
        id=str(m.id),
        user_id=str(u.id),
        email=u.email,
        full_name=u.full_name,
        role=m.role,
        status=m.status,
        billing_access=m.billing_access,
    )


@router.get("", response_model=list[MemberRead])
def list_members(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MemberRead]:
    _, membership = current
    rows = db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == membership.organization_id)
        .order_by(Membership.created_at)
    ).all()
    members = [_member_read(m, u) for m, u in rows]
    # The list stays open (assignment dropdowns need id→name for every role),
    # but email + billing flags are management data — redact below admin.
    if membership.role not in ("owner", "admin"):
        for m in members:
            m.email = ""
            m.billing_access = False
    return members


@router.patch("/{member_id}", response_model=MemberRead)
def update_member(
    member_id: uuid.UUID,
    payload: MemberUpdate,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemberRead:
    actor_user, caller = current

    if caller.role not in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only owners and admins can update members",
        )

    target = db.scalar(
        select(Membership).where(
            Membership.id == member_id,
            Membership.organization_id == caller.organization_id,
        )
    )
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    # Anti-escalation: admins cannot grant owner or billing_access
    if caller.role == "admin":
        if payload.role == "owner":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the owner can promote another member to owner",
            )
        if payload.billing_access is True:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the owner can grant billing access",
            )

    # Admins cannot touch other admins or higher ranks
    caller_rank = ROLE_HIERARCHY.get(caller.role, 0)
    target_rank = ROLE_HIERARCHY.get(target.role, 0)
    if caller.role == "admin" and target_rank >= caller_rank:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot modify other admins or higher roles",
        )

    # Prevent demoting the only owner
    if payload.role and payload.role != "owner" and target.role == "owner":
        owner_count = db.scalar(
            select(Membership).where(
                Membership.organization_id == caller.organization_id,
                Membership.role == "owner",
                Membership.status == "active",
            )
        )
        if owner_count and owner_count.id == target.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot change role of the only owner",
            )

    prev_role = target.role
    prev_status = target.status
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(target, field, value)

    # Owner always retains billing access
    if target.role == "owner":
        target.billing_access = True

    extra: dict = {}
    if payload.status and payload.status != prev_status:
        extra["prev_status"] = prev_status
    if payload.role and payload.role != prev_role:
        extra["prev_role"] = prev_role

    write_audit_log(
        db,
        organization_id=caller.organization_id,
        actor_user_id=actor_user.id,
        action="member.updated",
        target_type="membership",
        target_id=target.id,
        payload={**payload.model_dump(exclude_unset=True), **extra},
    )
    db.commit()
    db.refresh(target)

    user = db.get(User, target.user_id)
    return _member_read(target, user)  # type: ignore[arg-type]


@router.post("/bulk-deactivate", response_model=BulkDeactivateResponse)
def bulk_deactivate(
    payload: BulkDeactivateRequest,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BulkDeactivateResponse:
    """Deactivate multiple members at once. Owner/admin only; cannot deactivate owners."""
    _, caller = current
    if caller.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")

    targets = db.scalars(
        select(Membership).where(
            Membership.id.in_(payload.member_ids),
            Membership.organization_id == caller.organization_id,
        )
    ).all()

    caller_rank = ROLE_HIERARCHY.get(caller.role, 0)
    count = 0
    for m in targets:
        if m.role == "owner":
            continue
        if caller.role == "admin" and ROLE_HIERARCHY.get(m.role, 0) >= caller_rank:
            continue
        m.status = "inactive"
        count += 1

    db.commit()
    return BulkDeactivateResponse(deactivated=count)
