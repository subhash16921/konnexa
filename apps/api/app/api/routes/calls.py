from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.api.deps import get_organization_id
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel
from app.models.identity import Organization
from app.schemas.calls import CallCreate, CallRead, CallStatusUpdate
from app.schemas.common import decode_cursor
from app.services import transcription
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


@router.get("/{call_id}/recording")
def stream_call_recording(
    call_id: uuid.UUID,
    request: Request,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream a call recording's audio through the platform.

    Twilio media URLs require the owning account's basic auth, so the browser
    can never play a RecordingUrl directly — this endpoint authenticates with
    the right account (master for softphone calls, subaccount for dialler)
    and streams the bytes. Range requests and length headers pass through so
    <audio> gets a working duration/progress bar and can seek.
    """
    call = db.scalar(
        select(Call).where(Call.id == call_id, Call.organization_id == organization_id)
    )
    if call is None or not call.recording_url:
        raise HTTPException(status_code=404, detail="Recording not found")
    org = db.get(Organization, organization_id)

    try:
        parsed = httpx.URL(call.recording_url)
    except httpx.InvalidURL as exc:
        raise HTTPException(status_code=502, detail="Invalid recording URL") from exc
    if not Path(parsed.path).suffix:
        parsed = parsed.copy_with(path=f"{parsed.path}.mp3")

    try:
        sid, token = transcription.recording_auth(parsed.path, org)
    except transcription.TranscriptionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    upstream_headers: dict[str, str] = {}
    range_header = request.headers.get("range")
    if range_header:
        upstream_headers["Range"] = range_header

    # auth goes on the Client, not build_request (httpx has no auth kwarg there).
    client = httpx.Client(timeout=httpx.Timeout(30.0), auth=(sid, token))
    upstream = client.send(
        client.build_request("GET", str(parsed), headers=upstream_headers), stream=True
    )
    if upstream.status_code not in (200, 206):
        upstream.close()
        client.close()
        raise HTTPException(status_code=502, detail="Provider refused the recording fetch")

    def _close() -> None:
        upstream.close()
        client.close()

    # Without Content-Length/Range passthrough the browser can't compute a
    # duration — the progress bar sits at zero while audio plays (found live).
    headers = {"Cache-Control": "private, max-age=3600", "Accept-Ranges": "bytes"}
    for h in ("content-length", "content-range"):
        if h in upstream.headers:
            headers[h] = upstream.headers[h]

    return StreamingResponse(
        upstream.iter_bytes(),
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "audio/mpeg"),
        background=BackgroundTask(_close),
        headers=headers,
    )
