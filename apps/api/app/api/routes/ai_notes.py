"""GET-only AI call-notes endpoint (AD-4): ACW hydrates by polling this.

The pipeline worker is the sole writer of call_ai_notes; this route only reads.
Tenant-scoped like routes/calls.py — RLS plus an explicit org filter.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.ai import CallAINote
from app.models.calls import Call
from app.models.identity import Membership, User
from app.services.call_visibility import can_view_call

router = APIRouter(prefix="/calls", tags=["calls"])


class CallAINoteRead(BaseModel):
    status: str
    summary: str | None = None
    suggested_disposition: str | None = None
    task_draft: dict | None = None
    language: str | None = None
    latency_ms: int | None = None

    model_config = {"from_attributes": True}


@router.get("/{call_id}/ai-notes", response_model=CallAINoteRead)
def get_call_ai_notes(
    call_id: uuid.UUID,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CallAINote:
    user, membership = current
    organization_id = membership.organization_id
    note = db.scalars(
        select(CallAINote).where(
            CallAINote.call_id == call_id,
            CallAINote.organization_id == organization_id,
        )
    ).first()
    # Same visibility rule as the call log: an agent must own the call.
    call = db.get(Call, call_id) if note else None
    if note is None or call is None or not can_view_call(db, call, user, membership):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No AI notes for this call"
        )
    return note
