from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.identity import User
from app.models.ops import AuditLog

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])

_EXPORT_CAP = 50_000


class AuditLogRead(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    action: str
    target_type: str
    target_id: uuid.UUID | None
    payload: dict
    created_at: str


def _require_manager(current: tuple) -> None:
    _, membership = current
    # The audit trail exposes role changes, entitlement history, and admin
    # actions — management data, not agent workspace data.
    if membership.role not in ("owner", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin or owner required")


def _filtered_stmt(
    organization_id: uuid.UUID,
    *,
    action: str | None,
    target_type: str | None,
    actor: str | None,
    from_date: datetime | None,
    to_date: datetime | None,
):
    """Shared select + filters for the list and export paths (search by
    action, target type, actor email/id, and date range)."""
    stmt = (
        select(AuditLog, User.email)
        .join(User, User.id == AuditLog.actor_user_id, isouter=True)
        .where(AuditLog.organization_id == organization_id)
        .order_by(AuditLog.created_at.desc())
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if target_type:
        stmt = stmt.where(AuditLog.target_type == target_type)
    if actor:
        # Accept a user-id or an email fragment.
        try:
            stmt = stmt.where(AuditLog.actor_user_id == uuid.UUID(actor))
        except ValueError:
            stmt = stmt.where(User.email.ilike(f"%{actor}%"))
    if from_date:
        stmt = stmt.where(AuditLog.created_at >= from_date)
    if to_date:
        stmt = stmt.where(AuditLog.created_at <= to_date)
    return stmt


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    actor: str | None = Query(default=None, description="Actor user-id or email fragment"),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogRead]:
    _require_manager(current)
    _, membership = current
    stmt = (
        _filtered_stmt(
            membership.organization_id,
            action=action,
            target_type=target_type,
            actor=actor,
            from_date=from_date,
            to_date=to_date,
        )
        .limit(limit)
        .offset(offset)
    )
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


@router.get("/export")
def export_audit_logs(
    action: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Full CSV export of the (filtered) audit trail for compliance evidence /
    SIEM ingest — not the ≤200-row page the UI shows. Owner/admin only."""
    _require_manager(current)
    _, membership = current
    stmt = _filtered_stmt(
        membership.organization_id,
        action=action,
        target_type=target_type,
        actor=actor,
        from_date=from_date,
        to_date=to_date,
    ).limit(_EXPORT_CAP)
    rows = db.execute(stmt).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Timestamp (UTC)", "Actor", "Action", "Target type", "Target id", "Details"])
    for log, email in rows:
        writer.writerow(
            [
                log.created_at.isoformat(),
                email or (str(log.actor_user_id) if log.actor_user_id else "system"),
                log.action,
                log.target_type,
                str(log.target_id) if log.target_id else "",
                "; ".join(f"{k}={v}" for k, v in (log.payload or {}).items()),
            ]
        )
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="konnexa-audit-{stamp}.csv"'},
    )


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
