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

from app.api.deps import get_organization_id
from app.db.session import get_db
from app.models.ai import CallAINote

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
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> CallAINote:
    note = db.scalars(
        select(CallAINote).where(
            CallAINote.call_id == call_id,
            CallAINote.organization_id == organization_id,
        )
    ).first()
    if note is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No AI notes for this call"
        )
    return note
