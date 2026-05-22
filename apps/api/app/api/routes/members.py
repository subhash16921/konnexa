from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.identity import Membership, User
from app.schemas.auth import MemberRead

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
