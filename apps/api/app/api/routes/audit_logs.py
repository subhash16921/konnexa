from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.identity import User
from app.models.ops import AuditLog

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


class AuditLogRead(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    action: str
    target_type: str
    target_id: uuid.UUID | None
    payload: dict
    created_at: str


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogRead]:
    _, membership = current
    # The audit trail exposes role changes, entitlement history, and admin
    # actions — management data, not agent workspace data (Talkdesk/Aircall
    # agents cannot view configuration or advanced reporting).
    if membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")

    stmt = (
        select(AuditLog, User.email)
        .join(User, User.id == AuditLog.actor_user_id, isouter=True)
        .where(AuditLog.organization_id == membership.organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if target_type:
        stmt = stmt.where(AuditLog.target_type == target_type)

    rows = db.execute(stmt).all()
    return [
        AuditLogRead(
            id=log.id,
            actor_user_id=log.actor_user_id,
            actor_email=email,
            action=log.action,
            target_type=log.target_type,
            target_id=log.target_id,
            payload=log.payload,
            created_at=log.created_at.isoformat(),
        )
        for log, email in rows
    ]


def write_audit_log(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: uuid.UUID | None = None,
    payload: dict | None = None,
) -> None:
    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        payload=payload or {},
    )
    db.add(entry)
