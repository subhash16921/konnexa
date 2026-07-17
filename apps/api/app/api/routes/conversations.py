from __future__ import annotations

import asyncio
import json as _json
import logging
import uuid
from datetime import UTC, datetime

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_organization_id
from app.core.cache import cache_bust, cache_epoch, cache_get, cache_set
from app.core.permissions import require_min_role
from app.core.redis import get_async_redis, get_redis
from app.db.session import get_db
from app.models.crm import Contact, ContactChannel, Note
from app.models.identity import Membership, User
from app.models.messaging import ChannelAccount, Conversation, Message
from app.schemas.common import decode_cursor, encode_cursor
from app.schemas.conversations import (
    ConversationCreate,
    ConversationRead,
    ConversationUpdate,
    MessageCreate,
    MessageRead,
)
from app.schemas.notes import NoteCreate, NoteRead
from app.services import twilio as twilio_svc
from app.services.entitlements import ensure_entitled
from app.services.team_access import (
    can_touch_conversation,
    inbox_is_personal,
    personal_inbox_clause,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix="/conversations", tags=["conversations"])

_CACHE_KEY = "cache:convos:{}"
CONV_CH = "org:{}:conversations"


def _publish_conv(r: redis_lib.Redis, org_id) -> None:
    """Push a conversation-updated signal to the org's Redis pub/sub channel. Best-effort."""
    try:
        r.publish(CONV_CH.format(org_id), _json.dumps({"type": "update"}))
    except Exception:  # noqa: BLE001
        pass


@router.get("/stream")
async def conversations_stream(
    request: Request,
    current: tuple[User, Membership] = Depends(get_current_user),
) -> StreamingResponse:
    """SSE stream: emits an event whenever the org's conversation list changes."""
    _, membership = current
    channel = CONV_CH.format(membership.organization_id)

    async def event_generator():
        async_r = get_async_redis()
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

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/{conversation_id}", response_model=ConversationRead)
def get_conversation(
    conversation_id: uuid.UUID,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Conversation:
    user, membership = current
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == membership.organization_id,
            Conversation.deleted_at.is_(None),
        )
    )
    if not conversation or not can_touch_conversation(db, conversation, user, membership):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    return conversation


_MSG_DEFAULT_LIMIT = 100


@router.get("/{conversation_id}/messages", response_model=list[MessageRead])
def list_messages(
    conversation_id: uuid.UUID,
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_MSG_DEFAULT_LIMIT, ge=1, le=500),
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Message]:
    user, membership = current
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == membership.organization_id,
        )
    )
    if not conversation or not can_touch_conversation(db, conversation, user, membership):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.sent_at.asc().nullsfirst(), Message.created_at.asc(), Message.id.asc())
        .limit(limit)
    )
    if after:
        try:
            sa_val, ca_val, id_val = decode_cursor(after)
            cursor_ca = datetime.fromisoformat(ca_val).replace(tzinfo=UTC)
            cursor_id = uuid.UUID(id_val)
            if sa_val is None:
                # cursor is in the NULLS FIRST section
                stmt = stmt.where(
                    or_(
                        and_(Message.sent_at.is_(None), Message.created_at > cursor_ca),
                        and_(
                            Message.sent_at.is_(None),
                            Message.created_at == cursor_ca,
                            Message.id > cursor_id,
                        ),
                        Message.sent_at.isnot(None),
                    )
                )
            else:
                cursor_sa = datetime.fromisoformat(sa_val).replace(tzinfo=UTC)
                stmt = stmt.where(
                    and_(
                        Message.sent_at.isnot(None),
                        or_(
                            Message.sent_at > cursor_sa,
                            and_(Message.sent_at == cursor_sa, Message.created_at > cursor_ca),
                            and_(
                                Message.sent_at == cursor_sa,
                                Message.created_at == cursor_ca,
                                Message.id > cursor_id,
                            ),
                        ),
                    )
                )
        except Exception:
            pass
    return list(db.scalars(stmt))


_CONV_DEFAULT_LIMIT = 50


@router.patch("/{conversation_id}", response_model=ConversationRead)
def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Conversation:
    user, membership = auth
    organization_id = membership.organization_id
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if not conversation or not can_touch_conversation(db, conversation, user, membership):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    if payload.assigned_to_user_id is not None:
        valid = db.scalar(
            select(Membership).where(
                Membership.user_id == payload.assigned_to_user_id,
                Membership.organization_id == organization_id,
                Membership.status == "active",
            )
        )
        if not valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assignee is not an active member of this organisation",
            )

    updates = payload.model_dump(exclude_unset=True)
    # SLA resolution clock: stamp resolved_at on the open→resolved transition,
    # clear it if the thread is reopened (so a re-resolve re-measures).
    if "status" in updates and updates["status"] != conversation.status:
        if updates["status"] == "resolved" and conversation.resolved_at is None:
            conversation.resolved_at = datetime.now(UTC)
        elif updates["status"] in ("open", "pending"):
            conversation.resolved_at = None
    for field, value in updates.items():
        setattr(conversation, field, value)
    db.commit()
    db.refresh(conversation)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    _publish_conv(r, organization_id)
    return conversation


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: uuid.UUID,
    current: tuple = Depends(get_current_user),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> None:
    _, membership = current
    if membership.role not in ("owner", "admin", "supervisor"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only supervisors and above can archive conversations",
        )
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
            Conversation.deleted_at.is_(None),
        )
    )
    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    conversation.deleted_at = datetime.now(UTC)
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))
    _publish_conv(r, organization_id)


def _conv_next_cursor(response: Response, rows: list, limit: int) -> None:
    """Emit X-Next-Cursor when a full page came back. Sort key mirrors the list
    ordering: (last_message_at DESC NULLS LAST, id DESC). Accepts ConversationRead
    models or cached dicts."""
    if len(rows) < limit:
        return
    last = rows[-1]
    lm = last["last_message_at"] if isinstance(last, dict) else last.last_message_at
    row_id = last["id"] if isinstance(last, dict) else last.id
    response.headers["X-Next-Cursor"] = encode_cursor(lm, row_id)


@router.get("", response_model=list[ConversationRead])
def list_conversations(
    response: Response,
    conv_status: str | None = Query(default=None, alias="status"),
    channel_type: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    assigned_to: str | None = Query(
        default=None, description='Filter by assignee: "me" or a member user id'
    ),
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_CONV_DEFAULT_LIMIT, ge=1, le=200),
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
):
    user, membership = current
    organization_id = membership.organization_id
    personal = inbox_is_personal(db, membership)
    has_filters = any([conv_status, channel_type, priority, assigned_to])
    # Personal-mode responses must never read or write the org-wide cache key —
    # an admin's cached page would otherwise be served to a scoped agent.
    use_cache = not has_filters and after is None and limit == _CONV_DEFAULT_LIMIT and not personal
    if use_cache:
        # Epoch BEFORE reading the DB — see cache_epoch: a concurrent write's
        # bust must invalidate this read's later cache_set.
        read_epoch = cache_epoch(r, _CACHE_KEY.format(organization_id))
        cached = cache_get(r, _CACHE_KEY.format(organization_id))
        if cached is not None:
            _conv_next_cursor(response, cached, limit)
            return cached

    stmt = (
        select(Conversation, Contact.display_name)
        .join(Contact, Contact.id == Conversation.contact_id, isouter=True)
        .where(
            Conversation.organization_id == organization_id,
            Conversation.deleted_at.is_(None),
        )
        .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.id.desc())
        .limit(limit)
    )
    if conv_status:
        stmt = stmt.where(Conversation.status == conv_status)
    if channel_type:
        stmt = stmt.where(Conversation.channel_type == channel_type)
    if priority:
        stmt = stmt.where(Conversation.priority == priority)
    if assigned_to:
        if assigned_to == "me":
            stmt = stmt.where(Conversation.assigned_to_user_id == user.id)
        else:
            try:
                stmt = stmt.where(Conversation.assigned_to_user_id == uuid.UUID(assigned_to))
            except ValueError:
                pass
    if personal:
        stmt = stmt.where(personal_inbox_clause(user))

    if after:
        try:
            lm_val, id_val = decode_cursor(after)
            cursor_id = uuid.UUID(id_val)
            if lm_val is None:
                # cursor is in the NULLS LAST section
                stmt = stmt.where(
                    and_(Conversation.last_message_at.is_(None), Conversation.id < cursor_id)
                )
            else:
                cursor_lm = datetime.fromisoformat(lm_val).replace(tzinfo=UTC)
                stmt = stmt.where(
                    or_(
                        Conversation.last_message_at < cursor_lm,
                        and_(
                            Conversation.last_message_at == cursor_lm,
                            Conversation.id < cursor_id,
                        ),
                        Conversation.last_message_at.is_(None),
                    )
                )
        except Exception:
            pass

    rows = db.execute(stmt).all()

    convos = [
        ConversationRead(
            id=conv.id,
            organization_id=conv.organization_id,
            contact_id=conv.contact_id,
            contact_display_name=name,
            channel_type=conv.channel_type,
            subject=conv.subject,
            status=conv.status,
            priority=conv.priority,
            last_message_at=conv.last_message_at,
            assigned_to_user_id=conv.assigned_to_user_id,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv, name in rows
    ]
    # Guarded like contacts/tasks/templates: only the default unfiltered first
    # page may write the cache. Unconditional cache_set let any cursor page or
    # filtered view poison the default key — a later poll/SSE refresh then
    # served one page-2 row as the whole inbox (flaky e2e + the PRD "All
    # channels is empty but the filter shows it" incident, 2026-07-15).
    if use_cache:
        cache_set(
            r,
            _CACHE_KEY.format(organization_id),
            [c.model_dump(mode="json") for c in convos],
            epoch=read_epoch,
        )
    _conv_next_cursor(response, convos, limit)
    return convos


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    response: Response,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Conversation:
    # Reuse the open thread for this contact+channel — mirrors the inbound
    # webhook's find-or-open. Without this, "New conversation" forked a
    # customer into parallel threads and inbound replies attached to whichever
    # one the webhook found first (Customer Zero friction, 2026-07-15).
    existing = db.scalar(
        select(Conversation).where(
            Conversation.organization_id == organization_id,
            Conversation.contact_id == payload.contact_id,
            Conversation.channel_type == payload.channel_type,
            Conversation.status == "open",
        )
    )
    if existing:
        response.status_code = status.HTTP_200_OK
        return existing

    # Attach the sending account for this channel (mirrors the webhook path)
    # so outbound dispatch knows which number to send from. Multi-number
    # orgs may name one explicitly; it must belong to this org + channel.
    account = None
    if payload.channel_account_id:
        account = db.scalar(
            select(ChannelAccount).where(
                ChannelAccount.id == payload.channel_account_id,
                ChannelAccount.organization_id == organization_id,
                ChannelAccount.channel_type == payload.channel_type,
                ChannelAccount.status == "active",
            )
        )
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="channel_account_id is not an active account for this channel",
            )
    if account is None:
        account = db.scalar(
            select(ChannelAccount).where(
                ChannelAccount.organization_id == organization_id,
                ChannelAccount.channel_type == payload.channel_type,
                ChannelAccount.status == "active",
            )
        )
    conversation = Conversation(
        organization_id=organization_id,
        contact_id=payload.contact_id,
        channel_type=payload.channel_type,
        channel_account_id=account.id if account else None,
        subject=payload.subject,
        priority=payload.priority,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return conversation


@router.post("/messages", response_model=MessageRead, status_code=201)
def create_message(
    payload: MessageCreate,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Message:
    user, membership = auth
    organization_id = membership.organization_id
    # Inbound messages exist only via provider webhooks — a client-supplied
    # "inbound" would fabricate what a customer said (and skip entitlements).
    if payload.direction != "outbound":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only outbound messages can be created here; inbound arrives via webhooks",
        )
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == payload.conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if conversation is None or not can_touch_conversation(db, conversation, user, membership):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if payload.direction == "outbound":
        ensure_entitled(db, organization_id, f"{conversation.channel_type}:outbound")
    now = datetime.now(UTC)
    message = Message(
        organization_id=organization_id,
        conversation_id=payload.conversation_id,
        contact_id=conversation.contact_id if conversation else None,
        direction=payload.direction,
        channel_type=conversation.channel_type if conversation else "sms",
        message_type=payload.message_type,
        body=payload.body,
        status="queued" if payload.direction == "outbound" else "received",
        sent_at=now if payload.direction == "outbound" else None,
    )
    if conversation:
        conversation.last_message_at = now
        # SLA first-response clock: the first agent reply on a thread that had
        # inbound stops it. Guard on prior inbound so a proactively created
        # outbound-first thread doesn't record an instant "response".
        if payload.direction == "outbound" and conversation.first_response_at is None:
            had_inbound = db.scalar(
                select(Message.id)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.direction == "inbound",
                )
                .limit(1)
            )
            if had_inbound is not None:
                conversation.first_response_at = now
    db.add(message)
    db.commit()

    if payload.direction == "outbound":
        _dispatch_outbound(db, message, conversation)
        db.commit()

    db.refresh(message)
    # Bust conversations cache — last_message_at just changed
    cache_bust(r, _CACHE_KEY.format(organization_id))
    _publish_conv(r, organization_id)
    return message


@router.get("/{conversation_id}/notes", response_model=list[NoteRead])
def list_conversation_notes(
    conversation_id: uuid.UUID,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Note]:
    user, membership = current
    organization_id = membership.organization_id
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if not conversation or not can_touch_conversation(db, conversation, user, membership):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    notes = list(
        db.scalars(
            select(Note)
            .where(
                Note.organization_id == organization_id,
                Note.conversation_id == conversation_id,
            )
            .order_by(Note.created_at)
        )
    )
    return notes


@router.post("/{conversation_id}/notes", response_model=NoteRead, status_code=201)
def create_conversation_note(
    conversation_id: uuid.UUID,
    payload: NoteCreate,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
) -> Note:
    user, membership = auth
    organization_id = membership.organization_id
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if not conversation or not can_touch_conversation(db, conversation, user, membership):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    note = Note(
        organization_id=organization_id,
        contact_id=conversation.contact_id,
        conversation_id=conversation_id,
        # Attribution: team notes are readable org-wide, so the author matters
        # (accountability — every shared-inbox product shows it).
        author_user_id=user.id,
        body=payload.body,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def _dispatch_outbound(db: Session, message: Message, conversation: Conversation | None) -> None:
    """Send an outbound SMS/WhatsApp via Twilio and record the result on the message.

    Failures are non-fatal: the message is marked "failed" and the API still
    returns. Voice and any non-Twilio channels are left untouched.

    NOTE: uses the master account (the trial number lives there). Once numbers are
    purchased into per-org subaccounts, route via twilio.client_for_org instead.
    """
    if conversation is None or message.channel_type not in ("sms", "whatsapp"):
        return

    channel_account = (
        db.get(ChannelAccount, conversation.channel_account_id)
        if conversation.channel_account_id
        else None
    )
    if channel_account is None:
        # Manually-created conversations carried no channel_account_id (only
        # webhook-created threads did), so their sends parked as "queued"
        # forever despite an assigned number (Customer Zero, 2026-07-15).
        # Fall back to the org's active account for this channel.
        channel_account = db.scalar(
            select(ChannelAccount).where(
                ChannelAccount.organization_id == message.organization_id,
                ChannelAccount.channel_type == message.channel_type,
                ChannelAccount.status == "active",
            )
        )
    to_channel = db.scalar(
        select(ContactChannel).where(
            ContactChannel.contact_id == conversation.contact_id,
            ContactChannel.channel_type == message.channel_type,
        )
    )
    if channel_account is None or to_channel is None:
        # No number configured for this conversation yet — leave it queued rather
        # than failed; it can be dispatched once a channel account/number exists.
        log.info("Message %s queued (no from/to number to send from)", message.id)
        return

    try:
        if message.channel_type == "whatsapp":
            sent = twilio_svc.send_whatsapp(
                from_number=channel_account.provider_account_id,
                to_number=to_channel.channel_value,
                body=message.body or "",
            )
        else:
            sent = twilio_svc.send_sms(
                from_number=channel_account.provider_account_id,
                to_number=to_channel.channel_value,
                body=message.body or "",
            )
        message.provider_message_id = sent.provider_message_id
        message.status = sent.status
    except Exception:
        log.exception("Failed to send outbound message %s", message.id)
        message.status = "failed"
