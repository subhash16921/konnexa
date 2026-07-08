"""Lead webhook ingestion (Story 3.1, AD-7).

Turns an authenticated external POST into a deduped Contact:
bearer-token lookup → RLS org context → raw body to webhook_events
(provider='lead_webhook') → upsert through uq_contact_channel.

Automation (auto-task / campaign enrolment) is stored on the config but
executed from Story 3.2 — nothing here reads `automation`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_url_token
from app.models.crm import Contact, ContactChannel
from app.models.leads import LeadWebhook
from app.models.ops import WebhookEvent
from app.services.contact_import import normalise_phone

log = logging.getLogger(__name__)

LEAD_WEBHOOK_PROVIDER = "lead_webhook"
LEAD_EVENT_TYPE = "lead.inbound"

# Reserved mapping targets that land on Contact columns; everything else
# goes into contact.metadata under the target key.
_TARGET_PHONE = "phone"
_TARGET_NAME = "name"
_TARGET_GIVEN = "given_name"
_TARGET_FAMILY = "family_name"
_CONTACT_TARGETS = {_TARGET_PHONE, _TARGET_NAME, _TARGET_GIVEN, _TARGET_FAMILY}

# Defaults when the config has no field_mapping: common payload key aliases.
_DEFAULT_PHONE_KEYS = ("phone", "mobile", "phone_number")
_DEFAULT_NAME_KEYS = ("name", "full_name")
_DEFAULT_EMAIL_KEYS = ("email",)


class LeadValidationError(Exception):
    """Payload resolved to no usable lead. Carries FastAPI-style field errors."""

    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__(str(errors))


def resolve_webhook(db: Session, raw_token: str) -> LeadWebhook | None:
    """Look up a config by bearer token. Runs pre-tenant-context (open SELECT policy)."""
    if not raw_token:
        return None
    return db.scalars(
        select(LeadWebhook).where(LeadWebhook.token_hash == hash_url_token(raw_token))
    ).first()


def event_id_for(config_id: Any, payload: dict) -> str:
    """Idempotency key: explicit caller `event_id` when present, else body hash.

    Only the dedicated `event_id` key is honored — generic `id` fields are form/
    page ids at many vendors and constant across submissions; treating them as
    delivery ids silently drops every lead after the first (review finding).
    Scoped per-config so identical bodies posted to two orgs never collide on
    uq_webhook_provider_event (provider is the fixed 'lead_webhook' string).
    """
    caller_id = payload.get("event_id")
    suffix = str(caller_id).strip() if caller_id is not None else ""
    if not suffix:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        suffix = hashlib.sha256(canonical.encode()).hexdigest()
    elif len(suffix) > 120:
        # Never truncate caller ids — two long ids sharing a prefix would
        # collide and mark a genuine lead as a replay. Hash instead.
        suffix = hashlib.sha256(suffix.encode()).hexdigest()
    # provider_event_id is String(180); uuid (36) + ':' + ≤120/64 chars fits.
    return f"{config_id}:{suffix}"


def store_lead_event(
    db: Session,
    *,
    provider_event_id: str,
    raw: dict,
    organization_id=None,
    error: str | None = None,
) -> WebhookEvent | None:
    """Persist the raw payload. Returns None on duplicate delivery (idempotency)."""
    event = WebhookEvent(
        organization_id=organization_id,
        provider=LEAD_WEBHOOK_PROVIDER,
        provider_event_id=provider_event_id,
        event_type=LEAD_EVENT_TYPE,
        received_at=datetime.now(UTC),
        raw_payload=raw,
        error=error,
    )
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return None
    return event


def map_payload(field_mapping: dict, payload: dict) -> dict[str, Any]:
    """Apply the config's field mapping (payload key → target).

    Targets 'phone'/'name'/'given_name'/'family_name' address Contact columns;
    any other target lands in contact.metadata (email included — contacts have
    no email column, per platform norm). Unmapped payload keys are dropped:
    the raw body is already stored, metadata stays curated.
    """
    mapped: dict[str, Any] = {}
    if field_mapping:
        for payload_key, target in field_mapping.items():
            if payload_key in payload and payload[payload_key] not in (None, ""):
                mapped[str(target)] = payload[payload_key]
    else:
        for key in _DEFAULT_PHONE_KEYS:
            if payload.get(key):
                mapped[_TARGET_PHONE] = payload[key]
                break
        for key in _DEFAULT_NAME_KEYS:
            if payload.get(key):
                mapped[_TARGET_NAME] = payload[key]
                break
        for key in _DEFAULT_EMAIL_KEYS:
            if payload.get(key):
                mapped["email"] = payload[key]
                break
    return mapped


def _resolve_phone(mapped: dict[str, Any]) -> str:
    raw_phone = mapped.get(_TARGET_PHONE)
    if raw_phone in (None, ""):
        raise LeadValidationError(
            [{"loc": ["phone"], "msg": "phone is required", "type": "missing"}]
        )
    e164 = normalise_phone(str(raw_phone))
    if not e164:
        raise LeadValidationError(
            [
                {
                    "loc": ["phone"],
                    "msg": f"could not parse '{raw_phone}' as a phone number",
                    "type": "value_error",
                }
            ]
        )
    return e164


def find_contact_by_phone(db: Session, organization_id, e164: str) -> Contact | None:
    """Dedupe lookup across every phone-bearing channel type.

    Includes `sms` — uq_contact_channel covers it, so a contact known only via
    an sms channel row would otherwise produce a duplicate. May return a
    soft-deleted contact; the caller decides how to handle revival.
    """
    channel = db.scalars(
        select(ContactChannel).where(
            ContactChannel.organization_id == organization_id,
            ContactChannel.channel_type.in_(("voice", "whatsapp", "sms")),
            ContactChannel.channel_value == e164,
        )
    ).first()
    return db.get(Contact, channel.contact_id) if channel else None


def _metadata_updates(mapped: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in mapped.items() if k not in _CONTACT_TARGETS}


def _ensure_channels(db: Session, contact: Contact, e164: str) -> bool:
    """Guarantee both voice + whatsapp channel rows exist for this phone.

    Returns True if the contact owns at least one channel row for this phone
    afterwards. False means every insert lost a uq_contact_channel race to a
    concurrently created contact — the caller must re-resolve to the winner.
    """
    existing = set(
        db.scalars(
            select(ContactChannel.channel_type).where(
                ContactChannel.organization_id == contact.organization_id,
                ContactChannel.contact_id == contact.id,
                ContactChannel.channel_value == e164,
            )
        ).all()
    )
    for channel_type, is_primary in (("voice", True), ("whatsapp", False)):
        if channel_type in existing:
            continue
        try:
            # Savepoint so a uq_contact_channel conflict (row owned by this or
            # another contact) never duplicates and never rolls back the
            # contact created earlier in this transaction.
            with db.begin_nested():
                db.add(
                    ContactChannel(
                        organization_id=contact.organization_id,
                        contact_id=contact.id,
                        channel_type=channel_type,
                        channel_value=e164,
                        is_primary=is_primary,
                    )
                )
            existing.add(channel_type)
        except IntegrityError:
            pass
    return bool(existing)


def ingest_lead(db: Session, config: LeadWebhook, payload: dict) -> tuple[int, dict, Contact, str]:
    """Create or update the Contact for a delivered lead.

    Returns (http_status, response_body, contact, e164) — contact/e164 feed
    the post-commit automation runner. Raises LeadValidationError on
    malformed payloads (missing/unparseable phone).
    """
    mapped = map_payload(config.field_mapping or {}, payload)
    e164 = _resolve_phone(mapped)

    contact = find_contact_by_phone(db, config.organization_id, e164)
    created = contact is None

    if created:
        contact = Contact(
            organization_id=config.organization_id,
            display_name=str(mapped.get(_TARGET_NAME) or e164)[:180],
            given_name=(str(mapped[_TARGET_GIVEN])[:100] if mapped.get(_TARGET_GIVEN) else None),
            family_name=(str(mapped[_TARGET_FAMILY])[:100] if mapped.get(_TARGET_FAMILY) else None),
            lifecycle_stage="lead",
            source=f"webhook:{config.name}"[:80],
            consent_status="unknown",
            metadata_=_metadata_updates(mapped),
        )
        db.add(contact)
        db.flush()
    else:
        # First-touch attribution stays stable: merge mapped fields into
        # metadata only — never overwrite display_name or source (epic AC 3).
        updates = _metadata_updates(mapped)
        if updates:
            contact.metadata_ = {**(contact.metadata_ or {}), **updates}

    if not _ensure_channels(db, contact, e164) and created:
        # Lost every channel insert to a concurrent delivery that created the
        # contact first: drop this zero-channel orphan (it would be invisible
        # to all future phone dedupe) and merge onto the winner instead.
        db.delete(contact)
        db.flush()
        winner = find_contact_by_phone(db, config.organization_id, e164)
        if winner is None:  # pragma: no cover — winner row must exist to have conflicted
            raise RuntimeError(f"channel conflict without owner for {e164}")
        contact, created = winner, False
        updates = _metadata_updates(mapped)
        if updates:
            contact.metadata_ = {**(contact.metadata_ or {}), **updates}

    if contact.deleted_at is not None:
        # A lead re-submitting from a soft-deleted contact is re-engagement:
        # revive it, otherwise the delivery reports success while the contact
        # stays invisible in the product (review finding).
        contact.deleted_at = None
        log.info(
            "konnexa.leads.contact_revived config=%s org=%s contact=%s",
            config.id,
            config.organization_id,
            contact.id,
        )

    log.info(
        "konnexa.leads.ingested config=%s org=%s contact=%s created=%s",
        config.id,
        config.organization_id,
        contact.id,
        created,
    )
    body = {"contact_id": str(contact.id), "created": created}
    return (201 if created else 200), body, contact, e164


# ---------------------------------------------------------------------------
# Post-ingestion automation (Story 3.2, FR-10)
# ---------------------------------------------------------------------------


_TITLE_PLACEHOLDER_RE = re.compile(r"\{(name|phone|source)\}")


def _render_title(template: str, *, name: str, phone: str, source: str) -> str:
    """Substitute exactly {name}/{phone}/{source}; everything else is literal.

    Deliberately NOT str.format: format specs enable multi-GB padding
    allocations ({name:>2000000000}), positional fields raise, and attribute/
    index access traverses objects (review findings). Regex substitution can
    do none of those and never raises.
    """
    values = {"name": name, "phone": phone, "source": source}
    return _TITLE_PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], template)


def _next_round_robin_assignee(db: Session, organization_id) -> Any | None:
    """Pick the next active non-viewer member, Redis-pointer round-robin.

    Fail-open: Redis trouble falls back to the first member; an org with no
    members yields None (task still created, unassigned — visibility beats
    assignment).
    """
    from app.models.identity import Membership

    user_ids = list(
        db.scalars(
            select(Membership.user_id)
            .where(
                Membership.organization_id == organization_id,
                Membership.status == "active",
                Membership.role != "viewer",
            )
            .order_by(Membership.created_at, Membership.id)
        )
    )
    if not user_ids:
        return None
    try:
        from app.core.redis import get_redis

        r = get_redis()
        key = f"leads:rr:{organization_id}"
        pointer = int(r.incr(key))
        r.expire(key, 90 * 86400)  # don't leak one key per org forever
    except Exception:  # noqa: BLE001 — assignment is best-effort
        log.warning("konnexa.leads.rr_fallback org=%s (redis unavailable)", organization_id)
        pointer = 1
    return user_ids[(pointer - 1) % len(user_ids)]


def _auto_task(
    db: Session, config: LeadWebhook, contact: Contact, e164: str, task_cfg: dict
) -> None:
    from app.models.crm import Task

    template = str(task_cfg.get("title") or "Follow up with {name}")
    title = _render_title(
        template,
        name=contact.display_name,
        phone=e164,
        source=contact.source or "",
    )
    db.add(
        Task(
            organization_id=config.organization_id,
            contact_id=contact.id,
            title=title[:220],
            status="open",
            priority="normal",
            assigned_to_user_id=_next_round_robin_assignee(db, config.organization_id),
        )
    )


def _enrol_in_campaign(
    db: Session, config: LeadWebhook, contact: Contact, e164: str, campaign_id
) -> str | None:
    """Insert a CampaignRecipient unless a guard skips it. Returns skip reason."""
    import uuid as _uuid

    from app.models.dialler import DNCEntry
    from app.models.templates import Campaign, CampaignRecipient
    from app.services.entitlements import SERVICES, check_entitlement

    try:
        campaign_uuid = _uuid.UUID(str(campaign_id))
    except (ValueError, AttributeError, TypeError):
        # Junk shapes in legacy/hand-edited rows must not become a DataError
        # that rolls back the whole automation step.
        return "enrolment_skipped: campaign_missing"

    campaign = db.scalars(
        select(Campaign).where(
            Campaign.id == campaign_uuid,
            Campaign.organization_id == config.organization_id,
            Campaign.deleted_at.is_(None),
        )
    ).first()
    if campaign is None:
        return "enrolment_skipped: campaign_missing"
    if campaign.status in ("completed", "cancelled", "archived"):
        # A recipient row on a finished campaign is never sent — silent lead
        # loss unless recorded (review finding).
        return f"enrolment_skipped: campaign_status {campaign.status}"

    dnc = db.scalars(
        select(DNCEntry).where(
            DNCEntry.organization_id == config.organization_id,
            DNCEntry.phone == e164,
        )
    ).first()
    if dnc is not None:
        return "enrolment_skipped: dnc"

    # AD-3: lead auto-enrolment is an enumerated enforcement boundary —
    # internal caller, so check_entitlement() directly (never a 403 here; the
    # external poster is not the tenant).
    service = f"{campaign.campaign_type}:outbound"
    if service not in SERVICES:  # future-proof: a 4th campaign_type must skip, not raise
        return f"enrolment_skipped: unknown_service {service}"
    if not check_entitlement(db, config.organization_id, service):
        return f"enrolment_skipped: entitlement_missing {service}"

    already = db.scalars(
        select(CampaignRecipient).where(
            CampaignRecipient.campaign_id == campaign.id,
            CampaignRecipient.contact_id == contact.id,
        )
    ).first()
    if already is not None:
        return "enrolment_skipped: already_enrolled"

    db.add(
        CampaignRecipient(
            organization_id=config.organization_id,
            campaign_id=campaign.id,
            contact_id=contact.id,
            status="pending",
        )
    )
    return None


def run_automation(org_id: str, config_id: str, contact_id: str, event_id: str, e164: str) -> None:
    """Execute the config's automation for a newly created contact (FR-10).

    Runs as a FastAPI BackgroundTask AFTER the response is sent, in its own
    session — a Redis/DB hiccup here can never stall the vendor's webhook
    call (review finding: 3×5s redis retries would otherwise push responses
    past vendor timeouts). Everything is best-effort (NFR-2): failures and
    skips are recorded on the stored webhook event. Runs only for newly
    created contacts — dedupe updates and replays must not re-trigger.

    The task and enrolment steps are isolated with their own commits:
    check_entitlement's internal failure rollback (entitlements.py) would
    otherwise discard an uncommitted Task added moments earlier (review
    finding), and a broken task step must not take enrolment down with it.
    """
    from app.db.session import SessionLocal, set_org_context
    from app.models.ops import WebhookEvent

    notes: list[str] = []
    with SessionLocal() as db:
        set_org_context(db, org_id)
        config = db.get(LeadWebhook, config_id)
        contact = db.get(Contact, contact_id)
        automation = (config.automation or {}) if config else {}
        if config is None or contact is None or not isinstance(automation, dict):
            return

        task_cfg = automation.get("task") or {}
        if isinstance(task_cfg, dict) and task_cfg.get("enabled") is True:
            try:
                _auto_task(db, config, contact, e164, task_cfg)
                db.commit()
                set_org_context(db, org_id)
            except Exception as exc:  # noqa: BLE001 — NFR-2: never surface
                log.exception("konnexa.leads.automation_failed config=%s step=task", config_id)
                db.rollback()
                set_org_context(db, org_id)
                notes.append(f"automation_failed: task {type(exc).__name__}")

        campaign_id = automation.get("campaign_id")
        if campaign_id:
            try:
                skip = _enrol_in_campaign(db, config, contact, e164, campaign_id)
                db.commit()
                set_org_context(db, org_id)
                if skip:
                    notes.append(skip)
            except Exception as exc:  # noqa: BLE001 — NFR-2: never surface
                log.exception("konnexa.leads.automation_failed config=%s step=campaign", config_id)
                db.rollback()
                set_org_context(db, org_id)
                notes.append(f"automation_failed: campaign {type(exc).__name__}")

        if notes:
            try:
                event = db.get(WebhookEvent, event_id)
                if event is not None:
                    joined = "; ".join(notes)
                    event.error = f"{event.error}; {joined}" if event.error else joined
                db.commit()
            except Exception:  # noqa: BLE001
                log.exception("konnexa.leads.automation_note_failed config=%s", config_id)
                db.rollback()
