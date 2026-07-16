"""Bulk template campaign dispatch (V1 workflow #5 — WhatsApp/SMS).

Runs in the functions worker off the `campaign_send` workflow message that the
campaign-status endpoint enqueues on activation (voice campaigns load the
dialler's Redis queue instead — this module never touches voice).

Design:
  - Processes recipients in batches; if pending remain and the campaign is
    still active, it re-enqueues itself — pause becomes effective at the next
    batch boundary and no single worker invocation runs unbounded.
  - Per-recipient commit: a crash between Twilio accept and commit can at
    worst double-send ONE message, never a batch.
  - DNC, soft-deleted contacts, and missing channels mark the recipient
    failed with the reason in last_error — visible in the recipients table.
  - Template {{name}}/{{phone}} render from the contact; unknown variables
    stay literal rather than guessing.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text

from app.core.config import settings
from app.core.redis import get_redis
from app.db.session import system_db_session
from app.models.crm import Contact, ContactChannel
from app.models.dialler import DNCEntry
from app.models.messaging import ChannelAccount, Conversation, Message
from app.models.templates import Campaign, CampaignRecipient, Template
from app.services import twilio as twilio_svc
from app.services.entitlements import check_entitlement

log = logging.getLogger(__name__)

BATCH_SIZE = 100
# Postgres advisory-lock namespace for campaign senders — one runner per
# campaign at a time (guards Service Bus redelivery + pause/resume overlap).
_LOCK_NAMESPACE = 0x43414D50  # "CAMP"

_TEMPLATE_VAR = re.compile(r"{{(name|phone)}}")


def _render(body: str, contact: Contact, phone: str) -> str:
    # Single pass so a contact-controlled name containing "{{phone}}" can't
    # inject the recipient's number; empty names get a neutral greeting.
    name = (contact.display_name or "").strip() or "there"
    return _TEMPLATE_VAR.sub(lambda m: name if m.group(1) == "name" else phone, body)


def _campaign_lock_key(campaign_id: uuid.UUID) -> int:
    # Stable signed bigint from the campaign UUID for pg_try_advisory_lock.
    return int.from_bytes(campaign_id.bytes[:8], "big", signed=True)


def _find_or_open_conversation(db, *, org_id, contact_id, channel_account_id, channel_type):
    conv = db.scalars(
        select(Conversation).where(
            Conversation.organization_id == org_id,
            Conversation.contact_id == contact_id,
            Conversation.channel_type == channel_type,
            Conversation.status == "open",
        )
    ).first()
    if conv:
        return conv
    conv = Conversation(
        organization_id=org_id,
        contact_id=contact_id,
        channel_account_id=channel_account_id,
        channel_type=channel_type,
        status="open",
        priority="normal",
    )
    db.add(conv)
    db.flush()
    return conv


def _fail(db, recipient: CampaignRecipient, reason: str) -> None:
    recipient.status = "failed"
    recipient.last_error = reason[:500]
    recipient.attempt_count += 1
    recipient.last_attempt_at = datetime.now(UTC)
    db.commit()


def run_campaign_send(campaign_id: str, org_id: str) -> None:
    """Send one batch of an active message campaign; re-enqueue if more remain."""
    try:
        campaign_uuid = uuid.UUID(str(campaign_id))
    except ValueError:
        # Poison message (bad SID) — swallow so Service Bus doesn't retry to
        # dead-letter; there is nothing to process.
        log.warning("campaign_send: invalid campaign_id %r — dropping", campaign_id)
        return

    with system_db_session(org_id) as db:
        # One runner per campaign: a redelivered message or a resume that
        # overlaps an in-flight batch must not double-send. Non-blocking —
        # the loser simply exits; the holder re-enqueues if work remains.
        lock_key = _campaign_lock_key(campaign_uuid)
        got_lock = db.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_key})
        if not got_lock:
            log.info("campaign_send: campaign %s already being sent — skipping", campaign_id)
            return
        try:
            # In dev (no Service Bus) the holder loops batch-by-batch on this
            # one session — no recursion, no per-batch connection.
            while _run_locked(db, campaign_id, org_id):
                pass
        finally:
            db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": lock_key})
            db.commit()

    try:
        get_redis().publish(f"org:{org_id}:conversations", '{"type": "update"}')
    except Exception:  # noqa: BLE001 — inbox nudge is best-effort
        pass


def _run_locked(db, campaign_id: str, org_id: str) -> bool:
    """Send one batch. Returns True if the dev-fallback loop should run again."""
    campaign = db.get(Campaign, campaign_id)
    if campaign is None or str(campaign.organization_id) != str(org_id):
        log.warning("campaign_send: campaign %s not found for org %s", campaign_id, org_id)
        return False
    if campaign.campaign_type not in ("whatsapp", "sms"):
        log.warning("campaign_send: %s is a %s campaign", campaign_id, campaign.campaign_type)
        return False
    if campaign.status != "active":
        log.info("campaign_send: campaign %s is %s — stopping", campaign_id, campaign.status)
        return False
    # Toggle-off between enqueue and consume must not send.
    service = f"{campaign.campaign_type}:outbound"
    if not check_entitlement(db, campaign.organization_id, service):
        log.warning("campaign_send: org %s lost %s — pausing campaign", org_id, service)
        campaign.status = "paused"
        db.commit()
        return False

    template = db.get(Template, campaign.template_id) if campaign.template_id else None
    if template is None or template.deleted_at is not None:
        log.warning("campaign_send: campaign %s has no usable template — pausing", campaign_id)
        campaign.status = "paused"
        db.commit()
        return False

    # Resolve the sending account. An explicit channel_account_id must belong
    # to this org AND this channel — a mismatched pick would otherwise send
    # from the wrong number or fail every recipient at Twilio.
    account = None
    if campaign.channel_account_id:
        account = db.get(ChannelAccount, campaign.channel_account_id)
        if account is not None and (
            account.organization_id != campaign.organization_id
            or account.channel_type != campaign.campaign_type
            or account.status != "active"
        ):
            account = None
    if account is None:
        account = db.scalar(
            select(ChannelAccount).where(
                ChannelAccount.organization_id == campaign.organization_id,
                ChannelAccount.channel_type == campaign.campaign_type,
                ChannelAccount.status == "active",
            )
        )
    if account is None:
        log.warning(
            "campaign_send: org %s has no active %s number — pausing campaign",
            org_id,
            campaign.campaign_type,
        )
        campaign.status = "paused"
        db.commit()
        return False

    # DNC is re-checked at SEND time: a number added to the list after
    # enrolment (agent flag, manual add) must not be blasted.
    dnc_phones = set(
        db.scalars(
            select(DNCEntry.phone).where(DNCEntry.organization_id == campaign.organization_id)
        )
    )

    recipients = list(
        db.scalars(
            select(CampaignRecipient)
            .where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.status == "pending",
            )
            .order_by(CampaignRecipient.created_at)
            .limit(BATCH_SIZE)
        )
    )

    for i, recipient in enumerate(recipients):
        # Honour a pause requested mid-batch (status flips in another txn).
        if i and i % 20 == 0:
            db.refresh(campaign)
            if campaign.status != "active":
                log.info("campaign_send: campaign %s paused mid-batch — stopping", campaign_id)
                return False
        if recipient.is_dnc:
            _fail(db, recipient, "skipped: do-not-contact")
            continue
        contact = db.get(Contact, recipient.contact_id)
        if contact is None or contact.deleted_at is not None:
            _fail(db, recipient, "skipped: contact deleted")
            continue
        if contact.consent_status == "opted_out":
            _fail(db, recipient, "skipped: contact opted out")
            continue
        channel = db.scalar(
            select(ContactChannel)
            .where(
                ContactChannel.contact_id == contact.id,
                ContactChannel.channel_type == campaign.campaign_type,
            )
            .order_by(ContactChannel.is_primary.desc(), ContactChannel.created_at)
        )
        if channel is None:
            _fail(db, recipient, f"skipped: contact has no {campaign.campaign_type} channel")
            continue
        if channel.channel_value in dnc_phones:
            _fail(db, recipient, "skipped: do-not-contact")
            continue

        body = _render(template.body, contact, channel.channel_value)
        conv = _find_or_open_conversation(
            db,
            org_id=campaign.organization_id,
            contact_id=contact.id,
            channel_account_id=account.id,
            channel_type=campaign.campaign_type,
        )
        message = Message(
            organization_id=campaign.organization_id,
            conversation_id=conv.id,
            contact_id=contact.id,
            direction="outbound",
            channel_type=campaign.campaign_type,
            message_type="template",
            body=body,
            status="queued",
        )
        db.add(message)
        # Commit the queued row BEFORE the provider call: if the send raises
        # after Twilio accepted, the audit row survives (mirrors the outbound
        # dispatch path) rather than vanishing on rollback.
        db.flush()
        try:
            if campaign.campaign_type == "whatsapp":
                sent = twilio_svc.send_whatsapp(
                    from_number=account.provider_account_id,
                    to_number=channel.channel_value,
                    body=body,
                )
            else:
                sent = twilio_svc.send_sms(
                    from_number=account.provider_account_id,
                    to_number=channel.channel_value,
                    body=body,
                )
            message.provider_message_id = sent.provider_message_id
            message.status = sent.status
            recipient.status = "sent"
            recipient.message_id = message.id
            recipient.attempt_count += 1
            recipient.last_attempt_at = datetime.now(UTC)
            conv.last_message_at = datetime.now(UTC)
            db.commit()
        except Exception as exc:  # noqa: BLE001 — one bad number must not stop the batch
            db.rollback()
            log.warning("campaign_send: send failed for recipient %s: %s", recipient.id, exc)
            _fail(db, recipient, f"send failed: {exc}")
        # Twilio long-codes sustain ~1 msg/sec; pacing keeps us under
        # carrier filtering thresholds. Skipped rows don't sleep.
        time.sleep(settings.campaign_send_pacing_seconds)

    remaining = db.scalar(
        select(CampaignRecipient.id)
        .where(
            CampaignRecipient.campaign_id == campaign.id,
            CampaignRecipient.status == "pending",
        )
        .limit(1)
    )
    if remaining is None:
        # Only complete if still active — never clobber a concurrent pause.
        db.refresh(campaign)
        if campaign.status == "active":
            campaign.status = "completed"
            campaign.sent_at = campaign.sent_at or datetime.now(UTC)
            db.commit()
            log.info("campaign_send: campaign %s completed", campaign_id)
        return False

    db.refresh(campaign)
    if campaign.status != "active":
        return False
    using_service_bus = bool(
        settings.azure_service_bus_namespace or settings.azure_service_bus_connection_string
    )
    if using_service_bus:
        # Hand the next batch to a fresh worker invocation and release the lock.
        from app.workers.service_bus import enqueue_workflow

        enqueue_workflow(
            {"type": "campaign_send", "campaign_id": str(campaign_id), "org_id": str(org_id)}
        )
        return False
    # Dev fallback: loop on this same session (no recursion, no new connection).
    return True
