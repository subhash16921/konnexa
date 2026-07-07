from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel
from app.schemas.calls import CallCreate, CallRead, CallStatusUpdate
from app.schemas.common import decode_cursor
from app.services.entitlements import SERVICE_VOICE_OUT, ensure_entitled

router = APIRouter(prefix="/calls", tags=["calls"])

_DEFAULT_LIMIT = 50


@router.get("", response_model=list[CallRead])
def list_calls(
    call_status: str | None = Query(default=None, alias="status"),
    direction: str | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_DEFAULT_LIMIT, ge=1, le=200),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Call]:
    stmt = (
        select(Call)
        .where(Call.organization_id == organization_id)
        .order_by(Call.started_at.desc().nullslast(), Call.id.desc())
        .limit(limit)
    )
    if call_status:
        stmt = stmt.where(Call.status == call_status)
    if direction:
        stmt = stmt.where(Call.direction == direction)
    if from_date:
        stmt = stmt.where(Call.started_at >= from_date)
    if to_date:
        stmt = stmt.where(Call.started_at <= to_date)

    if after:
        try:
            sa_val, id_val = decode_cursor(after)
            cursor_id = uuid.UUID(id_val)
            if sa_val is None:
                stmt = stmt.where(and_(Call.started_at.is_(None), Call.id < cursor_id))
            else:
                cursor_sa = datetime.fromisoformat(sa_val).replace(tzinfo=UTC)
                stmt = stmt.where(
                    or_(
                        Call.started_at < cursor_sa,
                        and_(Call.started_at == cursor_sa, Call.id < cursor_id),
                        Call.started_at.is_(None),
                    )
                )
        except Exception:
            pass

    calls = list(db.scalars(stmt))
    numbers = {(c.from_number if c.direction == "inbound" else c.to_number) for c in calls}
    numbers.discard(None)
    name_map: dict[str, str] = {}
    if numbers:
        rows = db.execute(
            select(ContactChannel.channel_value, Contact.display_name)
            .join(Contact, Contact.id == ContactChannel.contact_id)
            .where(
                ContactChannel.organization_id == organization_id,
                ContactChannel.channel_value.in_(numbers),
            )
        ).all()
        name_map = {cv: dn for cv, dn in rows}
    for c in calls:
        party = c.from_number if c.direction == "inbound" else c.to_number
        c._contact_name = name_map.get(party)
    return calls


@router.post("", response_model=CallRead, status_code=201)
def create_call(
    payload: CallCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Call:
    if payload.direction == "outbound":
        ensure_entitled(db, organization_id, SERVICE_VOICE_OUT)
    call = Call(organization_id=organization_id, **payload.model_dump())
    db.add(call)
    db.commit()
    db.refresh(call)
    return call


@router.patch("/{call_id}/status", response_model=CallRead)
def update_call_status(
    call_id: uuid.UUID,
    payload: CallStatusUpdate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Call:
    call = db.get(Call, call_id)
    if not call or call.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(call, field, value)
    db.commit()
    db.refresh(call)
    return call
