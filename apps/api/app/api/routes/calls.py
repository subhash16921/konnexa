from __future__ import annotations

import re
import threading
import time
import uuid
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_organization_id
from app.core.permissions import require_min_role
from app.db.session import get_db
from app.models.ai import CallAINote
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel
from app.models.identity import Membership, Organization, User
from app.schemas.calls import CallCreate, CallRead, CallStatusUpdate
from app.schemas.common import decode_cursor
from app.services import transcription
from app.services.call_visibility import calls_scope_clause, can_view_call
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
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Call]:
    user, membership = current
    organization_id = membership.organization_id
    stmt = (
        select(Call)
        .where(Call.organization_id == organization_id)
        .order_by(Call.started_at.desc().nullslast(), Call.id.desc())
        .limit(limit)
    )
    # Agents (and viewers) see their own + unattributed calls (Aircall/Talkdesk
    # default); team supervisors see their team's; the org-wide log is an
    # (un-teamed) supervisor/admin/owner surface.
    scope = calls_scope_clause(db, user, membership)
    if scope is not None:
        stmt = stmt.where(scope)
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
    # AI note summaries ride the row (one batched query) — hiding them behind
    # the Recording expander buried the most useful column (found live).
    if calls:
        summaries = dict(
            db.execute(
                select(CallAINote.call_id, CallAINote.summary).where(
                    CallAINote.call_id.in_([c.id for c in calls]),
                    CallAINote.status == "completed",
                )
            ).all()
        )
        for c in calls:
            c._ai_summary = summaries.get(c.id)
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
    current: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
) -> Call:
    user, membership = current
    call = db.get(Call, call_id)
    if (
        not call
        or call.organization_id != membership.organization_id
        or not can_view_call(db, call, user, membership)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(call, field, value)
    db.commit()
    db.refresh(call)
    return call


# ── Recording audio: local RFC-7233 range server ─────────────────────────────
#
# Browsers only draw a working seek bar when the origin honours byte ranges
# EXACTLY (206 + Content-Range, 416 on unsatisfiable). Twilio's .mp3 media is
# transcoded on the fly and can't be trusted with Range — forwarding it while
# advertising Accept-Ranges broke the player (bar pinned full at 0:06/0:33).
# So we fetch the full audio once (32 kbps mp3 ≈ 240 KB/min), cache briefly,
# and serve ranges ourselves.

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
_AUDIO_CACHE: OrderedDict[str, tuple[float, bytes, str]] = OrderedDict()
_AUDIO_CACHE_LOCK = threading.Lock()
_AUDIO_CACHE_TTL = 900.0  # scrub-session length, not a durability promise
_AUDIO_CACHE_MAX_ENTRIES = 8
_AUDIO_CACHE_MAX_ENTRY_BYTES = 8 * 1024 * 1024  # don't hold hour-long calls


def _fetch_recording_audio(url: str, sid: str, token: str) -> tuple[bytes, str]:
    """Full recording bytes + content type, with a small TTL/LRU cache so a
    scrubbing session doesn't re-download from Twilio on every seek."""
    now = time.monotonic()
    with _AUDIO_CACHE_LOCK:
        hit = _AUDIO_CACHE.get(url)
        if hit and now - hit[0] < _AUDIO_CACHE_TTL:
            _AUDIO_CACHE.move_to_end(url)
            return hit[1], hit[2]

    resp = httpx.get(url, auth=(sid, token), timeout=httpx.Timeout(60.0))
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Provider refused the recording fetch")
    content = resp.content
    ctype = resp.headers.get("content-type", "audio/mpeg").split(";")[0].strip()

    if len(content) <= _AUDIO_CACHE_MAX_ENTRY_BYTES:
        with _AUDIO_CACHE_LOCK:
            _AUDIO_CACHE[url] = (now, content, ctype)
            _AUDIO_CACHE.move_to_end(url)
            while len(_AUDIO_CACHE) > _AUDIO_CACHE_MAX_ENTRIES:
                _AUDIO_CACHE.popitem(last=False)
    return content, ctype


def _parse_range(header: str, total: int) -> tuple[int, int] | None:
    """Single-range bytes=a-b / a- / -n → (start, end) inclusive, or None."""
    m = _RANGE_RE.match(header.strip())
    if not m:
        return None
    start_s, end_s = m.group(1), m.group(2)
    if start_s == "" and end_s == "":
        return None
    if start_s == "":  # suffix: last n bytes
        n = int(end_s)
        if n == 0:
            return None
        start = max(total - n, 0)
        return (start, total - 1)
    start = int(start_s)
    if start >= total:
        return None
    end = min(int(end_s), total - 1) if end_s else total - 1
    if end < start:
        return None
    return (start, end)


@router.get("/{call_id}/recording")
def stream_call_recording(
    call_id: uuid.UUID,
    request: Request,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Serve a call recording with exact byte-range semantics.

    Twilio media URLs require the owning account's basic auth, so the browser
    can never play a RecordingUrl directly — this endpoint authenticates with
    the right account (master for softphone calls, subaccount for dialler)
    and answers Range requests itself so <audio> gets a real seek bar.
    """
    user, membership = current
    organization_id = membership.organization_id
    call = db.scalar(
        select(Call).where(Call.id == call_id, Call.organization_id == organization_id)
    )
    if call is None or not call.recording_url or not can_view_call(db, call, user, membership):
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

    content, ctype = _fetch_recording_audio(str(parsed), sid, token)
    total = len(content)
    common = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600"}

    range_header = request.headers.get("range")
    if range_header:
        rng = _parse_range(range_header, total)
        if rng is None:
            return Response(
                status_code=416,
                headers={**common, "Content-Range": f"bytes */{total}"},
            )
        start, end = rng
        return Response(
            content[start : end + 1],
            status_code=206,
            media_type=ctype,
            headers={**common, "Content-Range": f"bytes {start}-{end}/{total}"},
        )

    return Response(content, media_type=ctype, headers=common)
