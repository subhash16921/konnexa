"""
Power dialler engine.

Key responsibilities:
  - Calling hours enforcement (B5)
  - Campaign queue management: load_campaign_queue, pop_next_recipient
  - Agent state management in Redis
  - dial_next: the core loop that drives an agent session forward
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from datetime import time as dtime
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.crm import Contact, ContactChannel
from app.models.dialler import CampaignCall, CampaignSession, DNCEntry
from app.models.messaging import ChannelAccount
from app.models.templates import Campaign, CampaignRecipient
from app.services import twilio as twilio_svc

# ─────────────────────────── Redis key helpers ────────────────────────────────

QUEUE_KEY = "campaign:{}:queue"  # List<recipient_id>
INFLIGHT_KEY = "campaign:{}:inflight"  # Set<recipient_id>
STATS_KEY = "campaign:{}:stats"  # Hash
AGENT_KEY = "agent:{}:dialler"  # Hash
ACW_KEY = "acw:{}:{}"  # (org_id, campaign_call_id)
DASHBOARD_CH = "org:{}:dashboard"  # Pub/Sub channel
DNC_KEY = "dnc:{}"  # Set<e164_phone>

AGENT_STATE_TTL = 8 * 3600  # 8 hours
INFLIGHT_TTL = 4 * 3600  # max call duration; auto-cleans stuck entries after a crash
DNC_TTL = 60  # seconds — short enough that manual removes propagate quickly


class AgentStatus(StrEnum):
    idle = "idle"
    dialling = "dialling"
    on_call = "on_call"
    acw = "acw"
    paused = "paused"


# ─────────────────────────── Calling hours (B5) ──────────────────────────────

TCPA_START = dtime(8, 0)  # 08:00 AM — regulatory floor
TCPA_END = dtime(21, 0)  # 09:00 PM — regulatory ceiling


def _resolve_tz(tz_str: str | None) -> ZoneInfo | None:
    if not tz_str:
        return None
    try:
        return ZoneInfo(tz_str)
    except (ZoneInfoNotFoundError, KeyError):
        return None


def calling_hours_ok(campaign: Campaign, contact_timezone: str | None = None) -> bool:
    """
    Return True if the current time falls within campaign calling hours.

    Timezone priority: contact_timezone → campaign.campaign_timezone → UTC.
    Hours are bounded by the TCPA floor (08:00–21:00) regardless of config.
    """
    if campaign.calling_hours_start is None or campaign.calling_hours_end is None:
        # No restriction configured — still enforce TCPA floor
        tz = _resolve_tz(contact_timezone) or _resolve_tz(campaign.campaign_timezone) or UTC
        now_t = datetime.now(tz).time().replace(tzinfo=None)
        return TCPA_START <= now_t <= TCPA_END

    tz = _resolve_tz(contact_timezone) or _resolve_tz(campaign.campaign_timezone) or UTC
    now_t = datetime.now(tz).time().replace(tzinfo=None)

    # Campaign config bounded by TCPA
    start = max(campaign.calling_hours_start, TCPA_START)
    end = min(campaign.calling_hours_end, TCPA_END)

    return start <= now_t <= end


# ─────────────────────────── Agent state ─────────────────────────────────────


def agent_state_get(r: redis.Redis, user_id: uuid.UUID) -> dict:
    return r.hgetall(AGENT_KEY.format(user_id)) or {}


def agent_state_set(r: redis.Redis, user_id: uuid.UUID, **fields: str) -> None:
    key = AGENT_KEY.format(user_id)
    r.hset(key, mapping={k: v for k, v in fields.items()})
    r.expire(key, AGENT_STATE_TTL)


def agent_state_clear(r: redis.Redis, user_id: uuid.UUID) -> None:
    r.delete(AGENT_KEY.format(user_id))


# ─────────────────────────── Queue management ────────────────────────────────


def load_campaign_queue(
    db: Session,
    r: redis.Redis,
    campaign_id: uuid.UUID,
    org_id: uuid.UUID,
) -> int:
    """
    Populate the Redis queue for a campaign from pending campaign_recipients.
    Called when a campaign transitions to 'active'.
    Idempotent: skips if queue already has items.
    Returns number of items loaded.
    """
    queue_key = QUEUE_KEY.format(campaign_id)

    # Already loaded — skip to avoid double-queuing on repeated activation
    if r.llen(queue_key) > 0:
        return 0

    recipients = db.scalars(
        select(CampaignRecipient).where(
            CampaignRecipient.campaign_id == campaign_id,
            CampaignRecipient.organization_id == org_id,
            CampaignRecipient.status == "pending",
            CampaignRecipient.is_dnc.is_(False),
        )
    ).all()

    if not recipients:
        return 0

    # RPUSH all IDs — pipeline for efficiency
    pipe = r.pipeline()
    for rec in recipients:
        pipe.rpush(queue_key, str(rec.id))
    pipe.execute()

    # Initialise stats hash
    r.hset(
        STATS_KEY.format(campaign_id),
        mapping={
            "total": len(recipients),
            "dialled": 0,
            "connected": 0,
            "pending": len(recipients),
            "dnc_skipped": 0,
            "exhausted": 0,
        },
    )

    return len(recipients)


def _publish(r: redis.Redis, org_id: uuid.UUID, event: dict) -> None:
    r.publish(DASHBOARD_CH.format(org_id), json.dumps(event))


# ─────────────────────────── dial_next engine ────────────────────────────────


@dataclass
class DialResult:
    action: str  # "dialling" | "queue_empty" | "hours_blocked" | "skipped_all"
    campaign_call_id: uuid.UUID | None = None
    twilio_call_sid: str | None = None
    skipped_count: int = 0
    reason: str = ""


_MAX_SKIP_PER_CALL = 50  # guard against infinite loop on all-exhausted queue


def dial_next(
    db: Session,
    r: redis.Redis,
    session: CampaignSession,
) -> DialResult:
    """
    Pop the next dialable recipient and initiate a Twilio call.

    Skips recipients that are:
      - exhausted (daily_attempt_count >= max_daily_attempts)
      - on the DNC list
      - already in-flight for this campaign

    Returns a DialResult describing what happened.
    """
    campaign = db.get(Campaign, session.campaign_id)
    if not campaign:
        return DialResult(action="queue_empty", reason="Campaign not found")

    # Single choke point: every continuation path (resume, disposition advance,
    # webhook voicemail, ACW worker) funnels through here, so a revoked or
    # expired outbound entitlement stops the dialler mid-session.
    from app.services.entitlements import check_entitlement

    if not check_entitlement(db, session.organization_id, f"{campaign.campaign_type}:outbound"):
        agent_state_set(r, session.agent_user_id, status=AgentStatus.paused.value)
        return DialResult(action="entitlement_missing", reason="Outbound entitlement revoked")

    # B5: calling hours gate
    if not calling_hours_ok(campaign):
        agent_state_set(r, session.agent_user_id, status=AgentStatus.paused.value)
        return DialResult(action="hours_blocked", reason="Outside calling hours")

    queue_key = QUEUE_KEY.format(session.campaign_id)
    inflight_key = INFLIGHT_KEY.format(session.campaign_id)

    # Load DNC set — Redis-first, 60 s TTL, falls back to DB on cache miss.
    dnc_cache_key = DNC_KEY.format(session.organization_id)
    _cached_dnc = r.smembers(dnc_cache_key)
    if _cached_dnc:
        dnc_set: set[str] = {p.decode() for p in _cached_dnc}
    else:
        dnc_set = set(
            db.scalars(
                select(DNCEntry.phone).where(DNCEntry.organization_id == session.organization_id)
            ).all()
        )
        if dnc_set:
            r.sadd(dnc_cache_key, *dnc_set)
        r.expire(dnc_cache_key, DNC_TTL)

    skipped = 0
    while skipped < _MAX_SKIP_PER_CALL:
        raw = r.lpop(queue_key)
        if raw is None:
            agent_state_set(r, session.agent_user_id, status=AgentStatus.idle.value)
            return DialResult(action="queue_empty", skipped_count=skipped, reason="Queue exhausted")

        recipient_id = uuid.UUID(raw)

        # Guard: skip if already in-flight (e.g. from concurrent sessions)
        if r.sismember(inflight_key, str(recipient_id)):
            skipped += 1
            continue

        recipient = db.get(CampaignRecipient, recipient_id)
        if not recipient:
            skipped += 1
            continue

        if recipient.is_dnc:
            r.hincrby(STATS_KEY.format(session.campaign_id), "dnc_skipped", 1)
            skipped += 1
            continue

        if recipient.daily_attempt_count >= campaign.max_daily_attempts:
            # Mark exhausted and skip
            recipient.status = "exhausted"
            r.hincrby(STATS_KEY.format(session.campaign_id), "exhausted", 1)
            skipped += 1
            continue

        # Get contact's voice phone number
        channel = db.scalar(
            select(ContactChannel).where(
                ContactChannel.contact_id == recipient.contact_id,
                ContactChannel.channel_type == "voice",
                ContactChannel.is_primary.is_(True),
            )
        )
        if not channel:
            skipped += 1
            continue

        contact_phone = channel.channel_value
        if contact_phone in dnc_set:
            recipient.is_dnc = True
            r.hincrby(STATS_KEY.format(session.campaign_id), "dnc_skipped", 1)
            skipped += 1
            continue

        # Get contact timezone for calling hours re-check per contact
        contact = db.get(Contact, recipient.contact_id)
        contact_tz = None
        if contact and contact.metadata_ and isinstance(contact.metadata_, dict):
            contact_tz = contact.metadata_.get("timezone")

        if not calling_hours_ok(campaign, contact_tz):
            # Put back on queue — contact is in a timezone where it's too early/late
            r.rpush(queue_key, str(recipient_id))
            skipped += 1
            continue

        # Get from-number (campaign channel account)
        channel_account = (
            db.get(ChannelAccount, campaign.channel_account_id)
            if campaign.channel_account_id
            else None
        )
        from_number = (
            channel_account.provider_account_id if channel_account else settings.twilio_from_number
        )
        if not from_number:
            return DialResult(action="queue_empty", reason="No from-number configured on campaign")

        # Mark in-flight before calling Twilio (prevents race).
        # Reset TTL so a crash can't leave recipients stuck forever.
        r.sadd(inflight_key, str(recipient_id))
        r.expire(inflight_key, INFLIGHT_TTL)

        # Create campaign_call record
        attempt_number = recipient.attempt_count + 1
        campaign_call = CampaignCall(
            organization_id=session.organization_id,
            campaign_id=session.campaign_id,
            session_id=session.id,
            campaign_recipient_id=recipient_id,
            attempt_number=attempt_number,
        )
        db.add(campaign_call)
        db.flush()  # get campaign_call.id

        # Update agent state before placing call
        contact_display = contact.display_name if contact else contact_phone
        agent_state_set(
            r,
            session.agent_user_id,
            status=AgentStatus.dialling.value,
            current_campaign_call_id=str(campaign_call.id),
            current_contact_name=contact_display,
            current_contact_phone=contact_phone,
            current_contact_id=str(contact.id) if contact else "",
            # hset merges: blank the previous call's id so it can't leak into
            # this dial's ACW (the status webhook sets the new one).
            current_call_id="",
        )

        # Initiate Twilio call
        base = settings.api_base_url.rstrip("/")
        subaccount_sid = channel_account.twilio_subaccount_sid if channel_account else None

        try:
            result = twilio_svc.initiate_dialler_call(
                from_number=from_number,
                to_number=contact_phone,
                twiml_url=f"{base}/v1/webhooks/twilio/dialler/twiml/{campaign_call.id}",
                status_callback_url=f"{base}/v1/webhooks/twilio/dialler/status",
                amd_enabled=campaign.amd_enabled,
                amd_callback_url=(
                    f"{base}/v1/webhooks/twilio/dialler/amd" if campaign.amd_enabled else None
                ),
                twilio_subaccount_sid=subaccount_sid,
            )
        except Exception as exc:
            # Roll back in-flight guard and campaign_call on Twilio error.
            # Put the recipient back at the front of the queue so it is retried.
            r.srem(inflight_key, str(recipient_id))
            r.lpush(queue_key, str(recipient_id))
            agent_state_set(r, session.agent_user_id, status=AgentStatus.idle.value)
            db.rollback()
            return DialResult(action="queue_empty", reason=f"Twilio error: {exc}")

        # Persist Twilio SID on campaign_call
        campaign_call.call_id = None  # will be set when Call record is created via webhook
        # Store twilio_call_sid temporarily in stats so webhook can look it up
        r.hset(
            f"dialler:twilio:{result.twilio_call_sid}",
            mapping={
                "campaign_call_id": str(campaign_call.id),
                "session_id": str(session.id),
                "org_id": str(session.organization_id),
                "recipient_id": str(recipient_id),
            },
        )
        r.expire(f"dialler:twilio:{result.twilio_call_sid}", 3600)

        # Update recipient counters
        recipient.attempt_count += 1
        recipient.daily_attempt_count += 1
        recipient.last_attempt_at = datetime.now(UTC)
        recipient.status = "dialling"

        # Update campaign stats
        r.hincrby(STATS_KEY.format(session.campaign_id), "dialled", 1)
        r.hincrby(STATS_KEY.format(session.campaign_id), "pending", -1)

        # Update session last_active_at
        session.last_active_at = datetime.now(UTC)

        db.commit()

        # Publish real-time event
        _publish(
            r,
            session.organization_id,
            {
                "type": "agent_dialling",
                "agent_id": str(session.agent_user_id),
                "session_id": str(session.id),
                "campaign_id": str(session.campaign_id),
            },
        )

        return DialResult(
            action="dialling",
            campaign_call_id=campaign_call.id,
            twilio_call_sid=result.twilio_call_sid,
            skipped_count=skipped,
        )

    # Exhausted skip limit without finding a dialable contact
    agent_state_set(r, session.agent_user_id, status=AgentStatus.idle.value)
    return DialResult(
        action="skipped_all",
        skipped_count=skipped,
        reason="All popped contacts were skipped",
    )
