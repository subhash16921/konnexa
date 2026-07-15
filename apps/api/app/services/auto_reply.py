"""After-hours WhatsApp auto-reply (product quick-wins, ID-37).

When an inbound WhatsApp message arrives outside the org's configured business
hours, send the org's auto-reply text back — once per conversation per
off-hours stretch (Redis SET NX with a TTL), so a customer sending five
messages at night gets one reply, not five.

Design constraints:
  - Fail-closed on Redis errors: a missed auto-reply is tolerable, spamming a
    customer because the dedupe flag was unavailable is not.
  - Never raises: called from the inbound webhook, which must always 204.
  - WhatsApp only for now — replying to inbound SMS costs per message and is a
    deliberate later decision; the inbound WA message opens a 24h session
    window in which the freeform reply is free-form (no template needed).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.redis import get_redis
from app.models.identity import Organization
from app.models.messaging import ChannelAccount, Conversation, Message
from app.services import twilio as twilio_svc
from app.services.entitlements import check_entitlement

log = logging.getLogger(__name__)

# One reply per conversation per off-hours stretch. 12h covers any overnight or
# weekend-day gap without a business-calendar computation; a fresh reply the
# next evening is acceptable (and arguably correct).
_DEDUPE_TTL_SECONDS = 12 * 3600


def is_within_business_hours(org: Organization, now: datetime | None = None) -> bool:
    """True when `now` falls inside the org's configured working window.

    Hours are minutes-of-day in the org's timezone; an end before the start
    means an overnight window (e.g. 22:00–06:00). Unknown timezones fall back
    to UTC rather than failing the webhook.
    """
    now = now or datetime.now(UTC)
    try:
        local = now.astimezone(ZoneInfo(org.timezone))
    except (KeyError, ValueError):
        local = now.astimezone(UTC)

    if str(local.isoweekday()) not in (org.business_days or ""):
        return False

    minutes = local.hour * 60 + local.minute
    start, end = org.business_hours_start, org.business_hours_end
    # A 23:59 end means "through end of day" — with the exclusive comparison,
    # minute 1439 would otherwise fall OUTSIDE and orgs configured 00:00–23:59
    # auto-reply to customers nightly at 23:59 (found as a once-a-day CI flake).
    if end == 1439:
        end = 1440
    if start <= end:
        return start <= minutes < end
    return minutes >= start or minutes < end  # overnight window


def maybe_send_after_hours_reply(
    db: Session,
    *,
    org: Organization,
    conversation: Conversation,
    account: ChannelAccount,
    to_number: str,
) -> None:
    """Send the auto-reply for an inbound WhatsApp message if all gates pass.

    Adds the outbound Message row to `db` WITHOUT committing — the caller owns
    the webhook transaction. Raises nothing; every failure is logged and
    swallowed (auto-reply must never break inbound message ingestion).
    """
    try:
        if not org.auto_reply_enabled or not (org.auto_reply_message or "").strip():
            return
        if is_within_business_hours(org):
            return
        if not check_entitlement(db, org.id, "whatsapp:outbound"):
            return

        flag = f"autoreply:{org.id}:{conversation.id}"
        try:
            claimed = get_redis().set(flag, "1", nx=True, ex=_DEDUPE_TTL_SECONDS)
        except Exception:  # noqa: BLE001 — fail-closed: no dedupe ⇒ no send
            log.warning("auto_reply: dedupe flag unavailable for conv %s", conversation.id)
            return
        if not claimed:
            return

        body = org.auto_reply_message.strip()
        sent = twilio_svc.send_whatsapp(
            from_number=account.provider_account_id,
            to_number=to_number,
            body=body,
        )
        db.add(
            Message(
                organization_id=org.id,
                conversation_id=conversation.id,
                contact_id=conversation.contact_id,
                direction="outbound",
                channel_type="whatsapp",
                message_type="text",
                body=body,
                provider_message_id=sent.provider_message_id,
                status=sent.status,
                sent_at=datetime.now(UTC),
            )
        )
        conversation.last_message_at = datetime.now(UTC)
        log.info("auto_reply: sent after-hours reply on conversation %s", conversation.id)
    except Exception:  # noqa: BLE001 — webhook must 204 regardless
        log.exception("auto_reply: failed for conversation %s", conversation.id)
