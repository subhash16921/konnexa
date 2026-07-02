from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.audit_logs import write_audit_log
from app.db.session import get_db
from app.models.identity import Membership, User
from app.schemas.auth import MemberRead, MemberUpdate

router = APIRouter(prefix="/members", tags=["members"])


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
    return [
        MemberRead(
            id=str(m.id),
            user_id=str(u.id),
            email=u.email,
            full_name=u.full_name,
            role=m.role,
            status=m.status,
        )
        for m, u in rows
    ]


@router.patch("/{member_id}", response_model=MemberRead)
def update_member(
    member_id: uuid.UUID,
    payload: MemberUpdate,
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MemberRead:
    _, caller = current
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

    prev_status = target.status
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(target, field, value)

    actor_user, _ = current
    extra = {"prev_status": prev_status} if payload.status and payload.status != prev_status else {}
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
    return MemberRead(
        id=str(target.id),
        user_id=str(target.user_id),
        email=user.email if user else "",
        full_name=user.full_name if user else "",
        role=target.role,
        status=target.status,
    )
