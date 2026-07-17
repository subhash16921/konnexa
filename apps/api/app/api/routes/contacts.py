from __future__ import annotations

import uuid
from datetime import UTC, datetime

import redis as redis_lib
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, get_organization_id
from app.api.routes.audit_logs import write_audit_log
from app.core.cache import (
    CONTACTS_LIST_CACHE_KEY,
    cache_bust,
    cache_epoch,
    cache_get,
    cache_set,
)
from app.core.limiter import limiter
from app.core.permissions import require_min_role, require_role
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel, ContactTag, Tag, Task
from app.models.identity import Membership, User
from app.models.messaging import Conversation
from app.schemas.calls import CallRead
from app.schemas.common import decode_cursor, encode_cursor
from app.schemas.contacts import (
    ContactChannelCreate,
    ContactChannelRead,
    ContactChannelUpdate,
    ContactCreate,
    ContactRead,
    ContactUpdate,
)
from app.schemas.conversations import ConversationRead
from app.schemas.dialler import ContactUploadResult
from app.schemas.tags import ContactTagAdd, TagRead
from app.schemas.tasks import TaskRead
from app.services import custom_fields as cf_service
from app.services.call_visibility import sees_org_wide_calls, team_user_ids
from app.services.contact_import import (
    AliasFieldResolver,
    ImportPipeline,
    normalise_phone,
    parse_csv,
)

router = APIRouter(prefix="/contacts", tags=["contacts"])

_CACHE_KEY = CONTACTS_LIST_CACHE_KEY
_MAX_IMPORT_BYTES = 5 * 1024 * 1024
_MAX_IMPORT_ROWS = 10_000


@router.get("/export")
def export_contacts(
    # Export is the canonical exfiltration path (the lead list IS the business
    # asset in telecalling) — supervisor+, server-side, and audit-logged. This
    # replaces the old client-side CSV button, which was invisible to the
    # server and exported only the loaded rows.
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
) -> Response:
    import csv
    import io

    user, membership = auth
    organization_id = membership.organization_id

    contacts = list(
        db.scalars(
            select(Contact)
            .where(Contact.organization_id == organization_id, Contact.deleted_at.is_(None))
            .options(selectinload(Contact.channels))
            .order_by(Contact.display_name)
        )
    )
    tag_rows = db.execute(
        select(ContactTag.contact_id, Tag.name)
        .join(Tag, Tag.id == ContactTag.tag_id)
        .where(Tag.organization_id == organization_id)
    ).all()
    tags_by_contact: dict[uuid.UUID, list[str]] = {}
    for cid, tag_name in tag_rows:
        tags_by_contact.setdefault(cid, []).append(tag_name)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Name", "Phone", "WhatsApp", "Stage", "Consent", "Tags"])
    for c in contacts:
        phone = next((ch.channel_value for ch in c.channels if ch.channel_type == "voice"), "")
        wa = next((ch.channel_value for ch in c.channels if ch.channel_type == "whatsapp"), "")
        writer.writerow(
            [
                c.display_name,
                phone,
                wa,
                c.lifecycle_stage,
                c.consent_status,
                "; ".join(sorted(tags_by_contact.get(c.id, []))),
            ]
        )

    write_audit_log(
        db,
        organization_id=organization_id,
        actor_user_id=user.id,
        action="contacts.export",
        target_type="contact",
        payload={"rows": len(contacts)},
    )
    db.commit()

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="konnexa-contacts-{stamp}.csv"'},
    )


@router.get("/{contact_id}", response_model=ContactRead)
def get_contact(
    contact_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Contact:
    contact = db.scalar(
        select(Contact)
        .where(
            Contact.id == contact_id,
            Contact.organization_id == organization_id,
            Contact.deleted_at.is_(None),
        )
        .options(selectinload(Contact.channels))
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return contact


_DEFAULT_LIMIT = 50


def _set_next_cursor(response: Response, rows: list, limit: int) -> None:
    """Emit X-Next-Cursor when a full page came back (there may be more). Keeps
    the response body a bare array — clients read the header to load the next
    page via ?after=<cursor>. Accepts ORM Contacts or cached dicts."""
    if len(rows) < limit:
        return
    last = rows[-1]
    updated_at = last["updated_at"] if isinstance(last, dict) else last.updated_at
    row_id = last["id"] if isinstance(last, dict) else last.id
    response.headers["X-Next-Cursor"] = encode_cursor(updated_at, row_id)


@router.get("", response_model=list[ContactRead])
@limiter.limit("60/minute")
def list_contacts(
    request: Request,
    response: Response,
    q: str | None = Query(default=None),
    lifecycle_stage: str | None = Query(default=None),
    consent_status: str | None = Query(default=None),
    source: str | None = Query(default=None),
    tag_id: uuid.UUID | None = Query(default=None),
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_DEFAULT_LIMIT, ge=1, le=200),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
):
    has_filters = any([q, lifecycle_stage, consent_status, source, tag_id])
    use_cache = not has_filters and after is None and limit == _DEFAULT_LIMIT
    if use_cache:
        # Epoch BEFORE reading the DB — see cache_epoch: a concurrent write's
        # bust must invalidate this read's later cache_set.
        read_epoch = cache_epoch(r, _CACHE_KEY.format(organization_id))
        cached = cache_get(r, _CACHE_KEY.format(organization_id))
        if cached is not None:
            _set_next_cursor(response, cached, limit)
            return cached

    stmt = (
        select(Contact)
        .where(Contact.organization_id == organization_id, Contact.deleted_at.is_(None))
        .options(selectinload(Contact.channels))
        .order_by(Contact.updated_at.desc(), Contact.id.desc())
        .limit(limit)
    )
    if q:
        stmt = (
            stmt.outerjoin(
                ContactChannel,
                and_(
                    ContactChannel.contact_id == Contact.id,
                    ContactChannel.organization_id == organization_id,
                ),
            )
            .where(
                or_(
                    Contact.display_name.ilike(f"%{q}%"),
                    ContactChannel.channel_value.ilike(f"%{q}%"),
                )
            )
            .distinct()
        )
    if lifecycle_stage:
        stmt = stmt.where(Contact.lifecycle_stage == lifecycle_stage)
    if consent_status:
        stmt = stmt.where(Contact.consent_status == consent_status)
    if source:
        stmt = stmt.where(Contact.source == source)
    if tag_id:
        stmt = stmt.join(
            ContactTag,
            and_(ContactTag.contact_id == Contact.id, ContactTag.tag_id == tag_id),
        )

    if after:
        try:
            ts_val, id_val = decode_cursor(after)
            cursor_ts = datetime.fromisoformat(ts_val).replace(tzinfo=UTC) if ts_val else None
            cursor_id = uuid.UUID(id_val)
            if cursor_ts is not None:
                stmt = stmt.where(
                    or_(
                        Contact.updated_at < cursor_ts,
                        and_(Contact.updated_at == cursor_ts, Contact.id < cursor_id),
                    )
                )
        except Exception:
            pass

    contacts = list(db.scalars(stmt))

    if use_cache:
        cache_set(
            r,
            _CACHE_KEY.format(organization_id),
            [ContactRead.model_validate(c).model_dump(mode="json") for c in contacts],
            epoch=read_epoch,
        )
    _set_next_cursor(response, contacts, limit)
    return contacts


def _e164_or_422(raw: str, field: str) -> str:
    """Canonicalise a phone-ish value to E.164 or reject with a clear 422.

    CSV import, the lead webhook, and the dialler all store E.164 via
    normalise_phone; manual entry storing raw strings created channel values
    that never matched them (duplicate detection and DNC checks missed).
    """
    e164 = normalise_phone(raw)
    if not e164:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"{field}: {raw!r} is not a valid phone number. "
                "Use the international +<country code> format for non-Indian numbers."
            ),
        )
    return e164


@router.post("", response_model=ContactRead, status_code=201)
def create_contact(
    payload: ContactCreate,
    response: Response,
    auth: tuple = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Contact:
    if payload.phone_number:
        payload.phone_number = _e164_or_422(payload.phone_number, "phone_number")
    if payload.whatsapp_number:
        payload.whatsapp_number = _e164_or_422(payload.whatsapp_number, "whatsapp_number")

    # Reject if any channel value already exists for this org
    channel_checks: list[tuple[str, str]] = []
    if payload.whatsapp_number:
        channel_checks.append(("whatsapp", payload.whatsapp_number))
    if payload.phone_number:
        channel_checks.append(("voice", payload.phone_number))

    if channel_checks:
        matches = list(
            db.scalars(
                select(ContactChannel).where(
                    ContactChannel.organization_id == organization_id,
                    or_(
                        *(
                            and_(
                                ContactChannel.channel_type == ct,
                                ContactChannel.channel_value == cv,
                            )
                            for ct, cv in channel_checks
                        )
                    ),
                )
            )
        )
        if matches:
            owners = [db.get(Contact, cid) for cid in {m.contact_id for m in matches}]
            if any(c.deleted_at is None for c in owners):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A contact with this phone number already exists in your organisation.",
                )
            if len(owners) == 1:
                # Restore-on-re-add: the number belongs to a soft-deleted
                # contact. "Add them again" is how users undo a mistaken
                # delete — resurrect the contact (history and all) with the
                # form's fresh details instead of blocking on a ghost.
                ghost = owners[0]
                ghost.deleted_at = None
                ghost.display_name = payload.display_name
                ghost.given_name = payload.given_name
                ghost.family_name = payload.family_name
                ghost.lifecycle_stage = payload.lifecycle_stage
                ghost.source = payload.source
                ghost.consent_status = payload.consent_status
                have = {(m.channel_type, m.channel_value) for m in matches}
                for ct, cv in channel_checks:
                    if (ct, cv) not in have:
                        db.add(
                            ContactChannel(
                                organization_id=organization_id,
                                contact_id=ghost.id,
                                channel_type=ct,
                                channel_value=cv,
                                is_primary=False,
                            )
                        )
                db.commit()
                db.refresh(ghost)
                cache_bust(r, _CACHE_KEY.format(organization_id))
                response.status_code = status.HTTP_200_OK
                return ghost
            # Numbers spread across several deleted contacts — ambiguous;
            # keep the conflict rather than guess which history to revive.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A contact with this phone number already exists in your organisation.",
            )

    try:
        custom_values = cf_service.validate_values(db, organization_id, payload.custom_fields)
    except cf_service.CustomFieldError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    contact = Contact(
        organization_id=organization_id,
        display_name=payload.display_name,
        given_name=payload.given_name,
        family_name=payload.family_name,
        lifecycle_stage=payload.lifecycle_stage,
        source=payload.source,
        consent_status=payload.consent_status,
        metadata_=custom_values,
    )
    db.add(contact)
    db.flush()

    if payload.whatsapp_number:
        db.add(
            ContactChannel(
                organization_id=organization_id,
                contact_id=contact.id,
                channel_type="whatsapp",
                channel_value=payload.whatsapp_number,
                is_primary=True,
            )
        )

    if payload.phone_number:
        db.add(
            ContactChannel(
                organization_id=organization_id,
                contact_id=contact.id,
                channel_type="voice",
                channel_value=payload.phone_number,
                is_primary=not payload.whatsapp_number,
            )
        )

    db.commit()
    db.refresh(contact)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return contact


@router.post("/import", response_model=ContactUploadResult, status_code=200)
@limiter.limit("5/minute")
def import_contacts(
    request: Request,
    file: UploadFile = File(...),
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin", "supervisor")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> ContactUploadResult:
    """Bulk CSV import without a campaign: same pipeline as the campaign
    upload (DNC check, batch dedupe, merge-on-existing), but rows with only
    a WhatsApp number are accepted and no recipients are created."""
    _, membership = auth
    org_id = membership.organization_id

    content = file.file.read(_MAX_IMPORT_BYTES + 1)
    if len(content) > _MAX_IMPORT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File too large — max {_MAX_IMPORT_BYTES // (1024 * 1024)} MB",
        )
    raw_rows, parse_errors = parse_csv(content)
    if parse_errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=parse_errors[0],
        )
    if len(raw_rows) > _MAX_IMPORT_ROWS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Too many rows — max {_MAX_IMPORT_ROWS} per import",
        )

    resolver = AliasFieldResolver()
    resolved = []
    dropped_errors: list[str] = []
    for i, raw in enumerate(raw_rows):
        row = resolver.resolve(raw)
        if row is None:
            # +2: 1-based line numbers, header on line 1
            dropped_errors.append(f"Row {i + 2}: no phone or WhatsApp value")
            continue
        row.row_index = i + 2
        resolved.append(row)

    pipeline = ImportPipeline(db=db, organization_id=org_id)
    result = pipeline.run(resolved)

    # rows dropped at resolve step (no phone/whatsapp column at all) count as invalid
    result.skipped_invalid_phone += len(dropped_errors)
    result.errors.extend(dropped_errors)
    del result.errors[201:]
    result.total_rows = len(raw_rows)

    cache_bust(r, _CACHE_KEY.format(org_id))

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


@router.patch("/{contact_id}", response_model=ContactRead)
def update_contact(
    contact_id: uuid.UUID,
    payload: ContactUpdate,
    auth: tuple = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Contact:
    contact = db.scalar(
        select(Contact)
        .where(
            Contact.id == contact_id,
            Contact.organization_id == organization_id,
            Contact.deleted_at.is_(None),
        )
        .options(selectinload(Contact.channels))
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    updates = payload.model_dump(exclude_unset=True)
    # Custom fields merge into metadata (validated against the org's schema);
    # handled here so the generic setattr loop below never touches metadata_.
    if "custom_fields" in updates:
        incoming = updates.pop("custom_fields") or {}
        merged = {**(contact.metadata_ or {}), **incoming}
        try:
            contact.metadata_ = cf_service.validate_values(db, organization_id, merged)
        except cf_service.CustomFieldError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    # Consent flips re-enable (or block) outreach — a compliance-relevant
    # change that must be attributable, especially opted_out → opted_in
    # (legitimate when the agent obtains opt-in on a call, but never silent).
    old_consent = contact.consent_status
    for field, value in updates.items():
        setattr(contact, field, value)
    if "consent_status" in updates and updates["consent_status"] != old_consent:
        user, _membership = auth
        write_audit_log(
            db,
            organization_id=organization_id,
            actor_user_id=user.id,
            action="contacts.consent_change",
            target_type="contact",
            target_id=contact.id,
            payload={"from": old_consent, "to": updates["consent_status"]},
        )
    db.commit()
    db.refresh(contact)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return contact


@router.delete("/{contact_id}", status_code=204)
def delete_contact(
    contact_id: uuid.UUID,
    # No mainstream telecalling CRM lets a plain agent delete records
    # (HubSpot: delete permission off for reps; Aircall: admin).
    auth: tuple = Depends(require_role("owner", "admin", "supervisor")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> None:
    contact = db.scalar(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.organization_id == organization_id,
            Contact.deleted_at.is_(None),
        )
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    contact.deleted_at = datetime.now(UTC)
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))


# ── Contact sub-resources ──────────────────────────────────────────────────────


@router.get("/{contact_id}/calls", response_model=list[CallRead])
def list_contact_calls(
    contact_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CallRead]:
    user, membership = current
    organization_id = membership.organization_id
    _assert_contact(contact_id, organization_id, db)
    # Match by contact_id OR the contact's numbers: softphone calls recorded
    # before the dial flow carried a contact id (and click-to-call from pages
    # without one) would otherwise never appear on the timeline (found live:
    # 'No activity yet' beside a visible call history).
    numbers_subq = select(ContactChannel.channel_value).where(
        ContactChannel.contact_id == contact_id,
        ContactChannel.organization_id == organization_id,
    )
    calls = list(
        db.scalars(
            select(Call)
            .where(
                Call.organization_id == organization_id,
                or_(
                    Call.contact_id == contact_id,
                    Call.to_number.in_(numbers_subq),
                    Call.from_number.in_(numbers_subq),
                ),
            )
            .order_by(Call.started_at.desc().nullslast(), Call.id.desc())
            .limit(limit)
        )
    )
    # Resolve contact name (same batch pattern as calls route)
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
    # The merged timeline stays visible to agents (core CRM), but recordings
    # and wrap-up notes on colleagues' calls are theirs alone — redact rather
    # than hide the row (matches the call-log scoping in routes/calls.py).
    rows = [CallRead.model_validate(c) for c in calls]
    if not sees_org_wide_calls(membership):
        visible_ids = {user.id}
    else:
        visible_ids = team_user_ids(db, membership)  # None → unrestricted
    if visible_ids is not None:
        for row, c in zip(rows, calls, strict=True):
            if c.agent_user_id is not None and c.agent_user_id not in visible_ids:
                row.recording_url = None
                row.notes = None
    return rows


@router.get("/{contact_id}/tasks", response_model=list[TaskRead])
def list_contact_tasks(
    contact_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Task]:
    _assert_contact(contact_id, organization_id, db)
    return list(
        db.scalars(
            select(Task)
            .where(Task.organization_id == organization_id, Task.contact_id == contact_id)
            .order_by(Task.due_at.asc().nullslast(), Task.created_at.desc())
            .limit(limit)
        )
    )


@router.get("/{contact_id}/conversations", response_model=list[ConversationRead])
def list_contact_conversations(
    contact_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> list[Conversation]:
    _assert_contact(contact_id, organization_id, db)
    return list(
        db.scalars(
            select(Conversation)
            .where(
                Conversation.organization_id == organization_id,
                Conversation.contact_id == contact_id,
            )
            .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.id.desc())
            .limit(limit)
        )
    )


def _assert_contact(contact_id: uuid.UUID, organization_id: uuid.UUID, db: Session) -> None:
    exists = db.scalar(
        select(Contact.id).where(
            Contact.id == contact_id,
            Contact.organization_id == organization_id,
            Contact.deleted_at.is_(None),
        )
    )
    if not exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")


# ── Contact channel management ─────────────────────────────────────────────────


@router.post(
    "/{contact_id}/channels",
    response_model=list[ContactChannelRead],
    status_code=201,
)
def add_contact_channel(
    contact_id: uuid.UUID,
    payload: ContactChannelCreate,
    auth: tuple = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> list[ContactChannel]:
    _assert_contact(contact_id, organization_id, db)
    payload.channel_value = _e164_or_422(payload.channel_value, "channel_value")
    existing = db.scalar(
        select(ContactChannel).where(
            ContactChannel.organization_id == organization_id,
            ContactChannel.channel_type == payload.channel_type,
            ContactChannel.channel_value == payload.channel_value,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This channel value already exists in your organisation.",
        )
    if payload.is_primary:
        db.execute(
            ContactChannel.__table__.update()
            .where(
                ContactChannel.contact_id == contact_id,
                ContactChannel.organization_id == organization_id,
            )
            .values(is_primary=False)
        )
    channel = ContactChannel(
        organization_id=organization_id,
        contact_id=contact_id,
        channel_type=payload.channel_type,
        channel_value=payload.channel_value,
        is_primary=payload.is_primary,
    )
    db.add(channel)
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return list(
        db.scalars(
            select(ContactChannel).where(
                ContactChannel.contact_id == contact_id,
                ContactChannel.organization_id == organization_id,
            )
        )
    )


@router.patch(
    "/{contact_id}/channels/{channel_id}",
    response_model=list[ContactChannelRead],
)
def update_contact_channel(
    contact_id: uuid.UUID,
    channel_id: uuid.UUID,
    payload: ContactChannelUpdate,
    auth: tuple = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> list[ContactChannel]:
    _assert_contact(contact_id, organization_id, db)
    channel = db.scalar(
        select(ContactChannel).where(
            ContactChannel.id == channel_id,
            ContactChannel.contact_id == contact_id,
            ContactChannel.organization_id == organization_id,
        )
    )
    if not channel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")
    if payload.channel_value is not None:
        channel.channel_value = _e164_or_422(payload.channel_value, "channel_value")
    if payload.is_primary is True:
        db.execute(
            ContactChannel.__table__.update()
            .where(
                ContactChannel.contact_id == contact_id,
                ContactChannel.organization_id == organization_id,
                ContactChannel.id != channel_id,
            )
            .values(is_primary=False)
        )
        channel.is_primary = True
    elif payload.is_primary is False:
        channel.is_primary = False
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return list(
        db.scalars(
            select(ContactChannel).where(
                ContactChannel.contact_id == contact_id,
                ContactChannel.organization_id == organization_id,
            )
        )
    )


@router.delete("/{contact_id}/channels/{channel_id}", status_code=204)
def delete_contact_channel(
    contact_id: uuid.UUID,
    channel_id: uuid.UUID,
    # Deleting the E.164 silently breaks DNC dedupe and call matching — keep
    # it agent+ (fixing a wrong number is daily work) but never viewer.
    auth: tuple = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> None:
    _assert_contact(contact_id, organization_id, db)
    channel = db.scalar(
        select(ContactChannel).where(
            ContactChannel.id == channel_id,
            ContactChannel.contact_id == contact_id,
            ContactChannel.organization_id == organization_id,
        )
    )
    if not channel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Channel not found")
    # Losing the E.164 silently breaks DNC dedupe and call matching — record
    # who removed which number.
    user, _membership = auth
    write_audit_log(
        db,
        organization_id=organization_id,
        actor_user_id=user.id,
        action="contacts.channel_delete",
        target_type="contact",
        target_id=contact_id,
        payload={"channel_type": channel.channel_type, "channel_value": channel.channel_value},
    )
    db.delete(channel)
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))


# ── Contact tag management ─────────────────────────────────────────────────────


@router.post("/{contact_id}/tags", response_model=list[TagRead], status_code=201)
def add_contact_tag(
    contact_id: uuid.UUID,
    payload: ContactTagAdd,
    auth: tuple = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> list[Tag]:
    _assert_contact(contact_id, organization_id, db)
    tag = db.scalar(
        select(Tag).where(Tag.id == payload.tag_id, Tag.organization_id == organization_id)
    )
    if not tag:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tag not found")
    already = db.scalar(
        select(ContactTag).where(
            ContactTag.contact_id == contact_id, ContactTag.tag_id == payload.tag_id
        )
    )
    if not already:
        db.add(ContactTag(contact_id=contact_id, tag_id=payload.tag_id))
        db.commit()
        cache_bust(r, _CACHE_KEY.format(organization_id))
    return list(
        db.scalars(
            select(Tag)
            .join(ContactTag, ContactTag.tag_id == Tag.id)
            .where(ContactTag.contact_id == contact_id)
            .order_by(Tag.name.asc())
        )
    )


@router.delete("/{contact_id}/tags/{tag_id}", status_code=204)
def remove_contact_tag(
    contact_id: uuid.UUID,
    tag_id: uuid.UUID,
    auth: tuple = Depends(require_min_role("agent")),
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> None:
    _assert_contact(contact_id, organization_id, db)
    ct = db.scalar(
        select(ContactTag).where(ContactTag.contact_id == contact_id, ContactTag.tag_id == tag_id)
    )
    if not ct:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tag not on contact")
    db.delete(ct)
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))
