from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.db.session import get_db
from app.models.calls import Call
from app.schemas.calls import CallCreate, CallRead, CallStatusUpdate

router = APIRouter(prefix="/calls", tags=["calls"])


@router.get("", response_model=list[CallRead])
def list_calls(
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Call]:
    stmt = (
        select(Call)
        .where(Call.organization_id == organization_id)
        .order_by(Call.started_at.desc().nullslast())
        .limit(100)
    )
    return list(db.scalars(stmt))


@router.post("", response_model=CallRead, status_code=201)
def create_call(
    payload: CallCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Call:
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
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(call, field, value)
    db.commit()
    db.refresh(call)
    return call
