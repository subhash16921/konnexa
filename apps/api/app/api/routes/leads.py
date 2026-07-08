"""Lead webhook routes (Story 3.1, FR-9, AD-7).

POST /leads/webhooks — org admin creates a named config; raw token shown once.
POST /leads/inbound  — public endpoint; the bearer token IS the auth (no JWT).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.limiter import limiter
from app.core.permissions import require_role
from app.core.security import generate_url_token
from app.db.session import SessionLocal, get_db, set_org_context
from app.models.identity import Membership, User
from app.models.leads import LeadWebhook
from app.models.ops import WebhookEvent
from app.schemas.leads import (
    LeadDeliveryRead,
    LeadWebhookCreate,
    LeadWebhookCreated,
    LeadWebhookRead,
)
from app.services import lead_ingest

log = logging.getLogger(__name__)

router = APIRouter(prefix="/leads", tags=["leads"])

# Reject oversized payloads before parsing: the endpoint is reachable without
# valid credentials and stores raw bodies — unbounded input is a disk/CPU DoS.
MAX_BODY_BYTES = 256 * 1024


@router.post("/webhooks", response_model=LeadWebhookCreated, status_code=201)
def create_lead_webhook(
    body: LeadWebhookCreate,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> LeadWebhookCreated:
    _, membership = auth

    if body.automation.campaign_id is not None:
        # A campaign id from the wrong org/environment would pass UUID-shape
        # validation and then silently skip every enrolment forever — the same
        # fail-at-create principle as the field_mapping phone-target check.
        from sqlalchemy import select

        from app.models.templates import Campaign

        campaign = db.scalars(
            select(Campaign).where(
                Campaign.id == body.automation.campaign_id,
                Campaign.organization_id == membership.organization_id,
                Campaign.deleted_at.is_(None),
            )
        ).first()
        if campaign is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="automation.campaign_id does not reference a campaign in this organisation",
            )
        if campaign.status in ("completed", "cancelled", "archived"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"campaign is {campaign.status} — new leads would never be sent",
            )

    raw_token, token_hash = generate_url_token()

    config = LeadWebhook(
        organization_id=membership.organization_id,
        name=body.name,
        token_hash=token_hash,
        field_mapping=body.field_mapping,
        automation=body.automation.to_stored(),
    )
    db.add(config)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # Only a name collision is a client error; anything else (FK, token
        # hash) is a server-side problem and must not masquerade as a 409.
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_lead_webhooks_org_name":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A lead webhook named '{body.name}' already exists",
            ) from exc
        raise
    db.refresh(config)

    return LeadWebhookCreated(
        id=str(config.id),
        name=config.name,
        url=f"{settings.api_base_url.rstrip('/')}/v1/leads/inbound",
        token=raw_token,
        field_mapping=config.field_mapping,
        automation=config.automation,
        created_at=config.created_at,
    )


def _webhook_read(config: LeadWebhook) -> LeadWebhookRead:
    return LeadWebhookRead(
        id=str(config.id),
        name=config.name,
        field_mapping=config.field_mapping,
        automation=config.automation,
        last_delivery_at=config.last_delivery_at,
        last_delivery_status=config.last_delivery_status,
        created_at=config.created_at,
    )


@router.get("/webhooks", response_model=list[LeadWebhookRead])
def list_lead_webhooks(
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> list[LeadWebhookRead]:
    _, membership = auth
    configs = db.scalars(
        select(LeadWebhook)
        .where(LeadWebhook.organization_id == membership.organization_id)
        .order_by(LeadWebhook.created_at.desc())
    ).all()
    return [_webhook_read(c) for c in configs]


def _get_org_webhook(db: Session, membership: Membership, webhook_id: str) -> LeadWebhook:
    import uuid as _uuid

    try:
        parsed = _uuid.UUID(str(webhook_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Lead webhook not found") from exc
    config = db.scalars(
        select(LeadWebhook).where(
            LeadWebhook.id == parsed,
            LeadWebhook.organization_id == membership.organization_id,
        )
    ).first()
    if config is None:
        raise HTTPException(status_code=404, detail="Lead webhook not found")
    return config


@router.delete("/webhooks/{webhook_id}", status_code=204)
def delete_lead_webhook(
    webhook_id: str,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    """Revoke: the token dies with the row. Delivery history stays in webhook_events."""
    _, membership = auth
    config = _get_org_webhook(db, membership, webhook_id)
    db.delete(config)
    db.commit()


@router.get("/webhooks/{webhook_id}/deliveries", response_model=list[LeadDeliveryRead])
def list_lead_webhook_deliveries(
    webhook_id: str,
    auth: tuple[User, Membership] = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> list[LeadDeliveryRead]:
    """Last 10 raw deliveries for debugging (AC 2). Keyed by the '{config_id}:' prefix."""
    _, membership = auth
    config = _get_org_webhook(db, membership, webhook_id)
    events = db.scalars(
        select(WebhookEvent)
        .where(
            WebhookEvent.provider == lead_ingest.LEAD_WEBHOOK_PROVIDER,
            WebhookEvent.provider_event_id.like(f"{config.id}:%"),
            # Belt-and-braces tenant scoping: the UUID prefix is unforgeable
            # today, but isolation shouldn't depend on that staying true.
            WebhookEvent.organization_id == membership.organization_id,
        )
        .order_by(WebhookEvent.received_at.desc())
        .limit(10)
    ).all()
    return [
        LeadDeliveryRead(
            id=str(e.id),
            received_at=e.received_at,
            status=e.status,
            error=e.error,
            raw_payload=e.raw_payload,
        )
        for e in events
    ]


def _candidate_tokens(request: Request) -> list[str]:
    """Bearer header first, then the ?token= fallback for header-less vendors.

    Both are tried: platforms that force their own Authorization header onto
    outbound webhooks must not block a valid query token (review finding).
    Scheme match is case-insensitive per RFC 7235.
    """
    tokens = []
    authorization = request.headers.get("Authorization", "")
    if authorization[:7].lower() == "bearer ":
        header_token = authorization[7:].strip()
        if header_token:
            tokens.append(header_token)
    query_token = request.query_params.get("token", "").strip()
    if query_token:
        tokens.append(query_token)
    return tokens


@router.post("/inbound")
@limiter.limit("120/minute")
async def inbound_lead(request: Request, background_tasks: BackgroundTasks) -> JSONResponse:
    """Turn an external POST into a contact (AD-7).

    Flow: resolve config by token hash (pre-tenant-context SELECT policy) →
    set RLS org context → store raw body in webhook_events (idempotent) →
    upsert contact through uq_contact_channel. The raw body is stored on
    EVERY path — including 401/422 — for debugging.

    Idempotency is status-aware: a duplicate of a *processed* delivery replays
    the original result with zero writes; a duplicate of a failed/invalid one
    is a vendor retry and re-runs ingestion against the same event row —
    otherwise one transient failure would poison the key and answer every
    retry with a bogus 422 (review finding).
    """
    body_bytes = await request.body()
    if len(body_bytes) > MAX_BODY_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Payload too large"})

    try:
        payload = json.loads(body_bytes)
        parse_error: str | None = None
        if not isinstance(payload, dict):
            payload = {"_raw": payload}
            parse_error = "request body must be a JSON object"
    except Exception:  # noqa: BLE001 — any undecodable body is a 422, still stored
        payload = {"_raw": body_bytes.decode(errors="replace")}
        parse_error = "request body is not valid JSON"

    with SessionLocal() as db:
        config = None
        for candidate in _candidate_tokens(request):
            config = lead_ingest.resolve_webhook(db, candidate)
            if config is not None:
                break

        if config is None:
            # Unknown/absent token: keep the debug trail, reveal nothing.
            lead_ingest.store_lead_event(
                db,
                provider_event_id=lead_ingest.event_id_for("unknown", payload),
                raw=payload,
                organization_id=None,
                error="invalid token",
            )
            db.commit()
            return JSONResponse(status_code=401, content={"detail": "Invalid webhook token"})

        org_id = config.organization_id
        provider_event_id = lead_ingest.event_id_for(config.id, payload)

        # RLS context before any tenant-scoped write.
        set_org_context(db, org_id)
        event = lead_ingest.store_lead_event(
            db, provider_event_id=provider_event_id, raw=payload, organization_id=org_id
        )

        if event is None:
            # Duplicate delivery. store_lead_event rolled back — restore the GUC.
            set_org_context(db, org_id)
            event = db.scalars(
                select(WebhookEvent).where(
                    WebhookEvent.provider == lead_ingest.LEAD_WEBHOOK_PROVIDER,
                    WebhookEvent.provider_event_id == provider_event_id,
                )
            ).first()
            if event is not None and event.status == "processed":
                # True replay: answer with the original result, write nothing.
                return _replay_response(db, config, payload)
            if event is None:  # pragma: no cover — conflicting row must exist
                return JSONResponse(status_code=500, content={"detail": "Lead ingestion failed"})
            # Retry of a failed/invalid delivery: fall through and re-process
            # this request's payload against the existing event row.
        else:
            # Commit the raw row on its own so a failing ingest can never
            # discard the debug trail (AC 4).
            db.commit()
            set_org_context(db, org_id)  # commit ended the transaction-local GUC

        try:
            if parse_error:
                raise lead_ingest.LeadValidationError(
                    [{"loc": ["body"], "msg": parse_error, "type": "value_error"}]
                )
            status_code, body, contact, e164 = lead_ingest.ingest_lead(db, config, payload)
            _finalize_delivery(db, config, event.id, "ok", None)
            db.commit()
            if body["created"]:
                # After the response, own session, best-effort (NFR-2): a
                # Redis/DB hiccup in automation must never stall the vendor's
                # webhook call; failures are recorded on the event.
                background_tasks.add_task(
                    lead_ingest.run_automation,
                    str(org_id),
                    str(config.id),
                    str(contact.id),
                    str(event.id),
                    e164,
                )
            return JSONResponse(status_code=status_code, content=body)
        except lead_ingest.LeadValidationError as exc:
            db.rollback()
            set_org_context(db, org_id)
            _finalize_delivery(db, config, event.id, "invalid", str(exc.errors))
            db.commit()
            return JSONResponse(status_code=422, content={"detail": exc.errors})
        except Exception:  # noqa: BLE001 — never lose the raw row on unexpected errors
            log.exception("konnexa.leads.ingest_failed config=%s", config.id)
            db.rollback()
            set_org_context(db, org_id)
            _finalize_delivery(db, config, event.id, "error", "internal error during ingestion")
            db.commit()
            return JSONResponse(status_code=500, content={"detail": "Lead ingestion failed"})


def _replay_response(db: Session, config: LeadWebhook, payload: dict) -> JSONResponse:
    """Recompute the processed delivery's result from the duplicate's own payload."""
    try:
        mapped = lead_ingest.map_payload(config.field_mapping or {}, payload)
        e164 = lead_ingest.normalise_phone(str(mapped.get("phone") or ""))
        contact = (
            lead_ingest.find_contact_by_phone(db, config.organization_id, e164) if e164 else None
        )
    except Exception:  # noqa: BLE001
        contact = None
    if contact is not None:
        return JSONResponse(
            status_code=200, content={"contact_id": str(contact.id), "created": False}
        )
    # Processed event but no resolvable contact (e.g. mapping changed since).
    return JSONResponse(
        status_code=200,
        content={"detail": "Delivery already processed", "contact_id": None, "created": False},
    )


def _finalize_delivery(
    db: Session, config: LeadWebhook, event_id, delivery_status: str, error: str | None
) -> None:
    """Stamp delivery health on the config and a terminal outcome on the event."""
    row = db.get(LeadWebhook, config.id)
    if row is not None:
        row.last_delivery_at = datetime.now(UTC)
        row.last_delivery_status = delivery_status
    event = db.get(WebhookEvent, event_id)
    if event is not None:
        if delivery_status == "ok":
            event.status = "processed"
            event.processed_at = datetime.now(UTC)
            event.error = None
        else:
            # "invalid" and "error" are both terminal failures — leaving them
            # 'received' would make rejected deliveries look forever-pending.
            event.status = "failed"
            event.error = error
