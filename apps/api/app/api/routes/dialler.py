"""
Dialler routes: CSV contact upload, DNC management, disposition codes, agent sessions.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import redis as redis_lib
import redis.asyncio as aioredis
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.cache import CONTACTS_LIST_CACHE_KEY, cache_bust
from app.core.config import settings
from app.core.limiter import limiter
from app.core.permissions import ROLE_HIERARCHY, require_min_role, require_role
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import ContactChannel, Task
from app.models.dialler import CampaignCall, CampaignSession, DispositionCode, DNCEntry
from app.models.identity import Membership, User
from app.models.messaging import ChannelAccount
from app.models.templates import Campaign, CampaignRecipient
from app.schemas.common import decode_cursor
from app.schemas.dialler import (
    AgentSessionSnapshot,
    AgentStateRead,
    ContactUploadResult,
    DispositionCodeCreate,
    DispositionCodeRead,
    DispositionCodeUpdate,
    DispositionSubmit,
    DNCEntryCreate,
    DNCEntryRead,
    MonitorCreate,
    MonitorUpdate,
    SessionAction,
    SessionCreate,
    SessionRead,
)
from app.schemas.templates import CampaignStatusUpdate
from app.services import campaign_sender
from app.services import twilio as twilio_svc
from app.services.contact_import import (
    AliasFieldResolver,
    ImportPipeline,
    normalise_phone,
    parse_csv,
)
from app.services.dialler import (
    ACW_KEY,
    DASHBOARD_CH,
    DNC_KEY,
    DNC_TTL,
    INFLIGHT_KEY,
    STATS_KEY,
    AgentStatus,
    agent_state_clear,
    agent_state_get,
    agent_state_set,
    calling_hours_ok,
    dial_next,
    load_campaign_queue,
)
from app.services.dlt import ensure_dlt_compliant
from app.services.entitlements import SERVICE_VOICE_OUT, ensure_entitled
from app.workers.service_bus import enqueue_workflow, schedule_dialler_retry

router = APIRouter(tags=["dialler"])


# ── CSV contact upload ────────────────────────────────────────────────────────


@router.post(
    "/campaigns/{campaign_id}/contacts/upload",
    response_model=ContactUploadResult,
    status_code=200,
)
@limiter.limit("5/minute")
def upload_campaign_contacts(
    request: Request,
    campaign_id: uuid.UUID,
    file: UploadFile = File(...),
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> ContactUploadResult:
    _, membership = auth
    org_id = membership.organization_id

    campaign = db.get(Campaign, campaign_id)
    if not campaign or campaign.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    content = file.file.read()
    raw_rows, parse_errors = parse_csv(content)
    if parse_errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=parse_errors[0],
        )

    resolver = AliasFieldResolver()
    resolved = []
    skipped_no_phone = 0
    for i, raw in enumerate(raw_rows):
        row = resolver.resolve(raw)
        if row is None:
            skipped_no_phone += 1
            continue
        row.row_index = i + 2  # 1-based line numbers, header on line 1
        resolved.append(row)

    pipeline = ImportPipeline(db=db, organization_id=org_id, campaign_id=campaign_id)
    result = pipeline.run(resolved)

    # rows dropped at resolve step (no phone column at all) add to invalid count
    result.skipped_invalid_phone += skipped_no_phone
    result.total_rows = len(raw_rows)

    # The pipeline can create/merge contacts — the contacts list cache is stale now.
    cache_bust(r, CONTACTS_LIST_CACHE_KEY.format(org_id))

    return ContactUploadResult(
        total_rows=result.total_rows,
        imported=result.imported,
        updated=result.updated,
        unchanged=result.unchanged,
        skipped_invalid_phone=result.skipped_invalid_phone,
        skipped_dnc=result.skipped_dnc,
        skipped_duplicate=result.skipped_duplicate,
        errors=result.errors,
    )


# ── DNC management ────────────────────────────────────────────────────────────

_DNC_DEFAULT_LIMIT = 100


@router.get(
    "/organizations/{org_id}/dnc",
    response_model=list[DNCEntryRead],
)
def list_dnc(
    org_id: uuid.UUID,
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_DNC_DEFAULT_LIMIT, ge=1, le=500),
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> list[DNCEntry]:
    _, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    stmt = (
        select(DNCEntry)
        .where(DNCEntry.organization_id == org_id)
        .order_by(DNCEntry.created_at.desc(), DNCEntry.id.desc())
        .limit(limit)
    )

    if after:
        try:
            ts_val, id_val = decode_cursor(after)
            cursor_ts = datetime.fromisoformat(ts_val).replace(tzinfo=UTC)
            cursor_id = uuid.UUID(id_val)
            stmt = stmt.where(
                or_(
                    DNCEntry.created_at < cursor_ts,
                    and_(DNCEntry.created_at == cursor_ts, DNCEntry.id < cursor_id),
                )
            )
        except Exception:
            pass

    return list(db.scalars(stmt))


@router.post(
    "/organizations/{org_id}/dnc",
    response_model=DNCEntryRead,
    status_code=201,
)
def add_dnc_entry(
    org_id: uuid.UUID,
    payload: DNCEntryCreate,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> DNCEntry:
    user, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    e164 = normalise_phone(payload.phone)
    if not e164:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot normalise phone number: {payload.phone!r}",
        )

    existing = db.scalar(
        select(DNCEntry).where(
            DNCEntry.organization_id == org_id,
            DNCEntry.phone == e164,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phone number is already on the DNC list",
        )

    entry = DNCEntry(
        organization_id=org_id,
        phone=e164,
        added_by_user_id=user.id,
        source="manual",
        reason=payload.reason,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    # Update cache immediately so the next dial_next sees the new entry.
    try:
        dnc_key = DNC_KEY.format(org_id)
        r.sadd(dnc_key, e164)
        r.expire(dnc_key, DNC_TTL)
    except Exception:
        pass
    return entry


@router.delete(
    "/organizations/{org_id}/dnc/{phone}",
    status_code=204,
)
def remove_dnc_entry(
    org_id: uuid.UUID,
    phone: str,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> None:
    _, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    e164 = normalise_phone(phone)
    lookup = e164 or phone  # fall back to raw value for lookup

    entry = db.scalar(
        select(DNCEntry).where(
            DNCEntry.organization_id == org_id,
            DNCEntry.phone == lookup,
        )
    )
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="DNC entry not found")

    db.delete(entry)
    db.commit()
    try:
        r.srem(DNC_KEY.format(org_id), lookup)
    except Exception:
        pass


@router.post(
    "/organizations/{org_id}/dnc/upload",
    response_model=dict,
    status_code=200,
)
def upload_dnc_csv(
    org_id: uuid.UUID,
    file: UploadFile = File(...),
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> dict:
    user, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    content = file.file.read()
    raw_rows, parse_errors = parse_csv(content)
    if parse_errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=parse_errors[0],
        )

    # Load existing DNC phones for dedup
    existing = set(
        db.scalars(select(DNCEntry.phone).where(DNCEntry.organization_id == org_id)).all()
    )

    added = 0
    skipped_invalid = 0
    skipped_duplicate = 0
    errors: list[str] = []

    for raw in raw_rows:
        # Accept any column named phone / mobile / number / etc.
        phone_raw = next(
            (
                v
                for k, v in raw.items()
                if k.strip().lower() in {"phone", "mobile", "number", "telephone"} and v
            ),
            None,
        )
        if not phone_raw:
            skipped_invalid += 1
            continue

        e164 = normalise_phone(phone_raw.strip())
        if not e164:
            skipped_invalid += 1
            errors.append(f"Invalid phone: {phone_raw!r}")
            continue

        if e164 in existing:
            skipped_duplicate += 1
            continue

        existing.add(e164)
        db.add(
            DNCEntry(
                organization_id=org_id,
                phone=e164,
                added_by_user_id=user.id,
                source="csv_upload",
            )
        )
        added += 1

    db.commit()
    # Bust the DNC cache so the next dial picks up the new entries.
    try:
        r.delete(DNC_KEY.format(org_id))
    except Exception:
        pass

    return {
        "total_rows": len(raw_rows),
        "added": added,
        "skipped_invalid": skipped_invalid,
        "skipped_duplicate": skipped_duplicate,
        "errors": errors[:20],  # cap error list in response
    }


# ── Disposition codes ─────────────────────────────────────────────────────────


@router.get(
    "/organizations/{org_id}/disposition-codes",
    response_model=list[DispositionCodeRead],
)
def list_disposition_codes(
    org_id: uuid.UUID,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
) -> list[DispositionCode]:
    _, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    return list(
        db.scalars(
            select(DispositionCode)
            .where(DispositionCode.organization_id == org_id)
            .order_by(DispositionCode.sort_order, DispositionCode.label)
        )
    )


@router.post(
    "/organizations/{org_id}/disposition-codes",
    response_model=DispositionCodeRead,
    status_code=201,
)
def create_disposition_code(
    org_id: uuid.UUID,
    payload: DispositionCodeCreate,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> DispositionCode:
    _, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    existing = db.scalar(
        select(DispositionCode).where(
            DispositionCode.organization_id == org_id,
            DispositionCode.code == payload.code,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Disposition code '{payload.code}' already exists for this org",
        )

    code = DispositionCode(organization_id=org_id, **payload.model_dump())
    db.add(code)
    db.commit()
    db.refresh(code)
    return code


@router.patch(
    "/organizations/{org_id}/disposition-codes/{code_id}",
    response_model=DispositionCodeRead,
)
def update_disposition_code(
    org_id: uuid.UUID,
    code_id: uuid.UUID,
    payload: DispositionCodeUpdate,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> DispositionCode:
    _, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    code = db.get(DispositionCode, code_id)
    if not code or code.organization_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Disposition code not found"
        )

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(code, field, value)

    db.commit()
    db.refresh(code)
    return code


@router.delete(
    "/organizations/{org_id}/disposition-codes/{code_id}",
    status_code=204,
)
def delete_disposition_code(
    org_id: uuid.UUID,
    code_id: uuid.UUID,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    _, membership = auth
    if membership.organization_id != org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    code = db.get(DispositionCode, code_id)
    if not code or code.organization_id != org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Disposition code not found"
        )

    db.delete(code)
    db.commit()


# ── Agent sessions ────────────────────────────────────────────────────────────


@router.post("/dialler/sessions", response_model=SessionRead, status_code=201)
@limiter.limit("20/minute")
def create_session(
    request: Request,
    payload: SessionCreate,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> CampaignSession:
    user, membership = auth
    ensure_entitled(db, membership.organization_id, SERVICE_VOICE_OUT)

    # One active/paused session per agent at a time
    existing = db.scalar(
        select(CampaignSession).where(
            CampaignSession.agent_user_id == user.id,
            CampaignSession.status.in_(["active", "paused"]),
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Leave your current campaign session first.",
        )

    campaign = db.get(Campaign, payload.campaign_id)
    if not campaign or campaign.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    if campaign.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Campaign is not active (current status: {campaign.status})",
        )

    if not calling_hours_ok(campaign):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Campaign calling hours have not started yet or have ended for today.",
        )

    now = datetime.now(UTC)
    session = CampaignSession(
        organization_id=membership.organization_id,
        campaign_id=payload.campaign_id,
        agent_user_id=user.id,
        status="active",
        started_at=now,
        last_active_at=now,
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    # Initialise agent Redis state
    agent_state_set(
        r,
        user.id,
        session_id=str(session.id),
        campaign_id=str(session.campaign_id),
        status=AgentStatus.idle.value,
    )

    # Auto-dial the first contact
    dial_next(db, r, session)

    return session


@router.get("/dialler/sessions/me", response_model=AgentStateRead)
def get_my_session(
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    r: redis_lib.Redis = Depends(get_redis),
) -> AgentStateRead:
    user, _ = auth
    state = agent_state_get(r, user.id)
    return AgentStateRead(**state)


@router.patch("/dialler/sessions/{session_id}", response_model=SessionRead)
def update_session(
    session_id: uuid.UUID,
    payload: SessionAction,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> CampaignSession:
    user, membership = auth

    session = db.get(CampaignSession, session_id)
    if not session or session.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    # Agents can only manage their own session; supervisors/admins can manage
    # any. (Was `rank < 2` — dead code, since agent rank IS 2: any agent could
    # pause/end a colleague's session. RBAC audit 2026-07-16.)
    rank = ROLE_HIERARCHY.get(membership.role, 0)
    if rank < ROLE_HIERARCHY["supervisor"] and session.agent_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    now = datetime.now(UTC)

    if payload.action == "pause":
        if session.status != "active":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Session is not active"
            )
        session.status = "paused"
        agent_state_set(r, session.agent_user_id, status=AgentStatus.paused.value)

    elif payload.action == "resume":
        if session.status != "paused":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Session is not paused"
            )
        session.status = "active"
        session.last_active_at = now
        db.commit()
        db.refresh(session)
        # dial_next may do its own commit/rollback — session status is already committed above
        dial_next(db, r, session)
        return session

    elif payload.action == "end":
        if session.status == "ended":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Session already ended"
            )
        session.status = "ended"
        session.ended_at = now
        agent_state_clear(r, session.agent_user_id)

    db.commit()
    db.refresh(session)
    return session


# ── Campaign activation — load Redis queue ────────────────────────────────────


@router.patch("/campaigns/{campaign_id}/status", response_model=dict)
def update_campaign_status(
    campaign_id: uuid.UUID,
    payload: CampaignStatusUpdate,
    background_tasks: BackgroundTasks,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> dict:
    """
    Transition a campaign status. When activating, loads the Redis queue.
    Valid transitions: draft→active, active→paused, paused→active, active→completed, *→archived
    """
    _, membership = auth

    campaign = db.get(Campaign, campaign_id)
    if not campaign or campaign.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")

    new_status = payload.status

    VALID_TRANSITIONS: dict[str, set[str]] = {
        "draft": {"active", "archived"},
        "active": {"paused", "completed", "archived"},
        "paused": {"active", "completed", "archived"},
        "completed": {"archived"},
        "archived": set(),
    }
    allowed = VALID_TRANSITIONS.get(campaign.status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot transition from '{campaign.status}' to '{new_status}'",
        )

    if new_status == "active":
        ensure_entitled(db, campaign.organization_id, f"{campaign.campaign_type}:outbound")
        # FR-12/AD-8: SMS campaigns hard-block on unregistered DLT templates.
        ensure_dlt_compliant(db, campaign)

    campaign.status = new_status
    db.commit()

    queued = 0
    if new_status == "active":
        if campaign.campaign_type == "voice":
            queued = load_campaign_queue(db, r, campaign.id, campaign.organization_id)
        else:
            # Message campaigns (V1 workflow #5): dispatch runs in the worker.
            payload = {
                "type": "campaign_send",
                "campaign_id": str(campaign.id),
                "org_id": str(campaign.organization_id),
            }
            if settings.azure_service_bus_namespace or settings.azure_service_bus_connection_string:
                enqueue_workflow(payload)
            else:
                # Dev fallback — same pattern as the AI-notes pipeline.
                background_tasks.add_task(
                    campaign_sender.run_campaign_send,
                    str(campaign.id),
                    str(campaign.organization_id),
                )

    return {"status": new_status, "queue_loaded": queued}


# ── Disposition + ACW (B7) ────────────────────────────────────────────────────


@router.post("/dialler/calls/{campaign_call_id}/disposition", status_code=200)
def submit_disposition(
    campaign_call_id: uuid.UUID,
    payload: DispositionSubmit,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> dict:
    """
    Agent submits a disposition for a completed dialler call.
    - Validates the agent owns the active ACW
    - Applies DNC auto-add if disposition triggers it
    - Creates a Task if disposition is 'callback_requested'
    - Cancels the ACW timer
    - Advances the agent to the next dial
    """
    user, membership = auth

    campaign_call = db.get(CampaignCall, campaign_call_id)
    if not campaign_call or campaign_call.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign call not found")

    session = db.get(CampaignSession, campaign_call.session_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    # Only the agent who owns the session can submit (or supervisors+).
    # (Same dead `rank < 2` fix as session management above.)
    rank = ROLE_HIERARCHY.get(membership.role, 0)
    if rank < ROLE_HIERARCHY["supervisor"] and session.agent_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    if campaign_call.acw_completed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Disposition already submitted for this call",
        )

    # Validate disposition code exists for org
    disp_code = db.scalar(
        select(DispositionCode).where(
            DispositionCode.organization_id == membership.organization_id,
            DispositionCode.code == payload.code,
        )
    )
    if not disp_code:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown disposition code: {payload.code!r}",
        )

    now = datetime.now(UTC)

    # Record disposition on campaign_call
    campaign_call.disposition_code = payload.code
    campaign_call.disposition_note = payload.note
    campaign_call.acw_completed_at = now
    if campaign_call.acw_started_at is None:
        campaign_call.acw_started_at = now

    # DNC auto-add
    if disp_code.triggers_dnc:
        recipient = db.get(CampaignRecipient, campaign_call.campaign_recipient_id)
        if recipient:
            recipient.is_dnc = True
            # Find the contact's voice channel to get the phone
            channel = db.scalar(
                select(ContactChannel).where(
                    ContactChannel.contact_id == recipient.contact_id,
                    ContactChannel.channel_type == "voice",
                    ContactChannel.is_primary.is_(True),
                )
            )
            if channel:
                existing_dnc = db.scalar(
                    select(DNCEntry).where(
                        DNCEntry.organization_id == membership.organization_id,
                        DNCEntry.phone == channel.channel_value,
                    )
                )
                if not existing_dnc:
                    db.add(
                        DNCEntry(
                            organization_id=membership.organization_id,
                            phone=channel.channel_value,
                            added_by_user_id=user.id,
                            source="agent_flag",
                            reason=f"Disposition: {disp_code.label}",
                        )
                    )

    # Callback Task creation
    if payload.code == "callback_requested":
        if not payload.scheduled_callback_at:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="scheduled_callback_at is required for callback_requested disposition",
            )
        recipient = db.get(CampaignRecipient, campaign_call.campaign_recipient_id)
        contact_id = recipient.contact_id if recipient else None
        db.add(
            Task(
                organization_id=membership.organization_id,
                contact_id=contact_id,
                conversation_id=None,
                assigned_to_user_id=user.id,
                title="Call back — campaign follow-up",
                status="open",
                priority="normal",
                due_at=payload.scheduled_callback_at,
            )
        )

    # Apply retry rule from disposition code
    campaign = db.get(Campaign, campaign_call.campaign_id)
    recipient = db.get(CampaignRecipient, campaign_call.campaign_recipient_id)
    if recipient and campaign:
        if (
            disp_code.retry_after_min is not None
            and campaign_call.attempt_number < disp_code.max_retries
            and not recipient.is_dnc
        ):
            retry_at = now + timedelta(minutes=disp_code.retry_after_min)
            recipient.next_retry_at = retry_at
            recipient.status = "pending"
            schedule_dialler_retry(
                campaign_id=campaign_call.campaign_id,
                recipient_id=recipient.id,
                org_id=membership.organization_id,
                enqueue_at=retry_at,
            )
        else:
            recipient.status = "exhausted"

    # Cancel ACW timer and release inflight lock
    r.delete(ACW_KEY.format(campaign_call.organization_id, campaign_call_id))
    r.srem(INFLIGHT_KEY.format(campaign_call.campaign_id), str(campaign_call.campaign_recipient_id))

    # Advance agent state
    agent_state_set(r, session.agent_user_id, status=AgentStatus.idle.value)

    db.commit()

    # Dial next contact if session still active
    db.refresh(session)
    if session.status == "active":
        dial_next(db, r, session)

    return {"status": "ok", "disposition": payload.code}


# ── Supervisor monitoring — B10 ───────────────────────────────────────────────


def _resolve_conference(db: Session, call: Call, subaccount_sid: str | None) -> str:
    """Return conference SID, looking it up from Twilio if not yet stored on Call."""
    if call.conference_sid:
        return call.conference_sid
    # Conference SID not yet written by the status callback — look up by name.
    # campaign_calls.call_id is indexed; this is a single-row lookup.
    campaign_call = db.scalar(select(CampaignCall).where(CampaignCall.call_id == call.id))
    if not campaign_call:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Call has no conference_sid yet"
        )
    name = f"dialler-{campaign_call.id}"
    sid = twilio_svc.get_conference_sid_by_name(name, twilio_subaccount_sid=subaccount_sid)
    if not sid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conference not found — call may not be active yet",
        )
    return sid


def _get_subaccount_sid(db: Session, call: Call) -> str | None:
    if not call.channel_account_id:
        return None
    ca = db.get(ChannelAccount, call.channel_account_id)
    return ca.twilio_subaccount_sid if ca else None


@router.post("/dialler/calls/{call_id}/monitor", status_code=200)
def start_monitor(
    call_id: uuid.UUID,
    payload: MonitorCreate,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> dict:
    """
    Supervisor joins an active dialler call in listen, whisper, or barge mode.
    Twilio dials the supervisor's browser via their client identity.
    Only one supervisor per call at a time.
    """
    user, membership = auth

    call = db.get(Call, call_id)
    if not call or call.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    if call.status != "in-progress":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Call is not in progress")
    if call.payload.get("supervisor_participant_sid"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A supervisor is already monitoring this call",
        )

    subaccount_sid = _get_subaccount_sid(db, call)
    conference_sid = _resolve_conference(db, call, subaccount_sid)

    # For whisper mode, find the agent's call SID in the conference
    agent_call_sid: str | None = None
    if payload.mode == "whisper":
        agent_call_sid = twilio_svc.get_agent_participant_call_sid(
            conference_sid,
            contact_call_sid=call.twilio_call_sid or "",
            twilio_subaccount_sid=subaccount_sid,
        )
        if not agent_call_sid:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Agent participant not found in conference — cannot whisper",
            )

    from_number = settings.twilio_from_number or ""
    if not from_number:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TWILIO_FROM_NUMBER is not configured",
        )

    try:
        participant = twilio_svc.add_conference_monitor(
            conference_sid=conference_sid,
            from_number=from_number,
            supervisor_identity=str(user.id),
            mode=payload.mode,
            agent_call_sid=agent_call_sid,
            twilio_subaccount_sid=subaccount_sid,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Twilio error: {exc}",
        ) from exc

    # Persist supervisor state in call payload
    call.payload = {
        **call.payload,
        "supervisor_user_id": str(user.id),
        "supervisor_participant_sid": participant.call_sid,
        "monitor_mode": payload.mode,
        "conference_sid": conference_sid,
    }
    if not call.conference_sid:
        call.conference_sid = conference_sid
    db.commit()

    return {
        "status": "monitoring",
        "mode": payload.mode,
        "supervisor_call_sid": participant.call_sid,
    }


@router.patch("/dialler/calls/{call_id}/monitor", status_code=200)
def update_monitor(
    call_id: uuid.UUID,
    payload: MonitorUpdate,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> dict:
    """Change monitoring mode (listen ↔ whisper ↔ barge) while the call is active."""
    user, membership = auth

    call = db.get(Call, call_id)
    if not call or call.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")

    supervisor_call_sid = call.payload.get("supervisor_participant_sid")
    if not supervisor_call_sid:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active monitor on this call",
        )
    if call.payload.get("supervisor_user_id") != str(user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not the monitoring supervisor for this call",
        )

    subaccount_sid = _get_subaccount_sid(db, call)
    conference_sid = call.conference_sid or call.payload.get("conference_sid")
    if not conference_sid:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Conference SID not found")

    agent_call_sid: str | None = None
    if payload.mode == "whisper":
        agent_call_sid = twilio_svc.get_agent_participant_call_sid(
            conference_sid,
            contact_call_sid=call.twilio_call_sid or "",
            twilio_subaccount_sid=subaccount_sid,
        )
        if not agent_call_sid:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Agent participant not found in conference",
            )

    try:
        twilio_svc.update_conference_monitor(
            conference_sid=conference_sid,
            supervisor_call_sid=supervisor_call_sid,
            mode=payload.mode,
            agent_call_sid=agent_call_sid,
            twilio_subaccount_sid=subaccount_sid,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Twilio error: {exc}"
        ) from exc

    call.payload = {**call.payload, "monitor_mode": payload.mode}
    db.commit()

    return {"status": "updated", "mode": payload.mode}


@router.delete("/dialler/calls/{call_id}/monitor", status_code=200)
def stop_monitor(
    call_id: uuid.UUID,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> dict:
    """Remove supervisor from the conference."""
    user, membership = auth

    call = db.get(Call, call_id)
    if not call or call.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")

    supervisor_call_sid = call.payload.get("supervisor_participant_sid")
    if not supervisor_call_sid:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No active monitor on this call"
        )

    subaccount_sid = _get_subaccount_sid(db, call)
    conference_sid = call.conference_sid or call.payload.get("conference_sid")
    if not conference_sid:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Conference SID not found")

    try:
        twilio_svc.remove_conference_monitor(
            conference_sid=conference_sid,
            supervisor_call_sid=supervisor_call_sid,
            twilio_subaccount_sid=subaccount_sid,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Twilio error: {exc}"
        ) from exc

    # Clear supervisor state from call payload
    updated = {
        k: v
        for k, v in call.payload.items()
        if k not in ("supervisor_user_id", "supervisor_participant_sid", "monitor_mode")
    }
    call.payload = updated
    db.commit()

    return {"status": "stopped"}


# ── Real-time dashboard — B11 ─────────────────────────────────────────────────


@router.get("/dialler/dashboard", response_model=list[AgentSessionSnapshot])
def dashboard_snapshot(
    auth: tuple[User, Membership] = Depends(require_min_role("supervisor")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> list[AgentSessionSnapshot]:
    """
    Point-in-time snapshot of all active/paused sessions for this org.
    Reads Redis for live agent state and campaign stats — sub-50ms response.
    """
    _, membership = auth
    org_id = membership.organization_id

    sessions = db.scalars(
        select(CampaignSession).where(
            CampaignSession.organization_id == org_id,
            CampaignSession.status.in_(["active", "paused"]),
        )
    ).all()

    snapshots = []
    for session in sessions:
        agent_state = agent_state_get(r, session.agent_user_id)
        campaign_stats = r.hgetall(STATS_KEY.format(session.campaign_id))
        snapshots.append(
            AgentSessionSnapshot(
                session_id=str(session.id),
                agent_user_id=str(session.agent_user_id),
                campaign_id=str(session.campaign_id),
                session_status=session.status,
                agent_status=agent_state.get("status"),
                current_campaign_call_id=agent_state.get("current_campaign_call_id"),
                campaign_stats=campaign_stats,
            )
        )

    return snapshots


@router.get("/dialler/dashboard/stream")
async def dashboard_stream(
    request: Request,
    auth: tuple[User, Membership] = Depends(require_min_role("supervisor")),
) -> StreamingResponse:
    """
    SSE stream of real-time dialler events for this org's dashboard.
    Sends a keepalive comment every 15 s to keep the connection alive through proxies.

    Event payload is JSON — see app/services/dialler._publish() for the schema.
    """
    _, membership = auth
    org_id = membership.organization_id
    channel = DASHBOARD_CH.format(org_id)

    async def event_generator():
        async_r = aioredis.from_url(settings.redis_url, decode_responses=True)
        pubsub = async_r.pubsub()
        await pubsub.subscribe(channel)
        last_keepalive = asyncio.get_event_loop().time()

        try:
            while True:
                if await request.is_disconnected():
                    break

                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                now = asyncio.get_event_loop().time()

                if message and message.get("type") == "message":
                    yield f"data: {message['data']}\n\n"
                    last_keepalive = now
                elif now - last_keepalive >= 15:
                    yield ": keepalive\n\n"
                    last_keepalive = now

                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            pass
        finally:
            await pubsub.unsubscribe(channel)
            await async_r.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ── Campaign stats (Redis) ────────────────────────────────────────────────────


@router.get("/dialler/campaigns/{campaign_id}/stats")
def get_campaign_stats(
    campaign_id: uuid.UUID,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> dict:
    """Return Redis stats hash for a campaign. Returns zeros if not yet loaded."""
    _, membership = auth
    # Tenancy: the stats key is only guessable-by-UUID safe if we verify the
    # campaign belongs to the caller's org (cross-tenant IDOR, audit 2026-07-16).
    campaign = db.get(Campaign, campaign_id)
    if campaign is None or campaign.organization_id != membership.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Campaign not found")
    stats = r.hgetall(STATS_KEY.format(campaign_id))
    return {
        "total": int(stats.get("total", 0)),
        "dialled": int(stats.get("dialled", 0)),
        "connected": int(stats.get("connected", 0)),
        "pending": int(stats.get("pending", 0)),
        "dnc_skipped": int(stats.get("dnc_skipped", 0)),
        "exhausted": int(stats.get("exhausted", 0)),
    }
