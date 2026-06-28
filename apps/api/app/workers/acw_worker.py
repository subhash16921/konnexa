"""
ACW (After Call Work) expiry worker.

Subscribes to Redis keyspace expiry notifications. When the ACW timer key
for a campaign call expires without the agent submitting a disposition, this
worker auto-dispositions the call as 'timer_expired' and advances the agent
to the next dial.

Run with:
    python -m app.workers.acw_worker

Requirements:
    Redis keyspace notifications must be enabled. The worker enables them
    automatically on startup via CONFIG SET, but this requires Redis to allow
    the CONFIG command (always available on self-hosted; may need NOEVICTION
    policy on Azure Managed Redis).
"""

from __future__ import annotations

import logging
import signal
import sys
import uuid
from datetime import UTC, datetime

import redis

from app.core.redis import get_redis
from app.db.session import SessionLocal, reset_rls_org_id, set_rls_org_id
from app.models.dialler import CampaignCall, CampaignSession
from app.services.dialler import (
    INFLIGHT_KEY,
    AgentStatus,
    agent_state_set,
    dial_next,
)

log = logging.getLogger(__name__)

ACW_KEY_PREFIX = "acw:"
# psubscribe pattern — wildcard DB index so this works regardless of redis URL DB
EXPIRY_PATTERN = "__keyevent@*__:expired"


def _handle_acw_expiry(org_id: uuid.UUID, campaign_call_id: uuid.UUID, r: redis.Redis) -> None:
    """
    Process a single ACW timer expiry:
    - Auto-disposition as 'timer_expired' if agent didn't submit
    - Remove from inflight
    - Set agent state to idle
    - Dial next contact
    """
    rls_token = set_rls_org_id(str(org_id))
    with SessionLocal() as db:
        campaign_call = db.get(CampaignCall, campaign_call_id)
        if not campaign_call:
            log.warning("ACW expiry: CampaignCall %s not found", campaign_call_id)
            return

        if campaign_call.disposition_code is not None:
            # Agent already submitted — expiry is a no-op
            log.debug(
                "ACW expiry: %s already has disposition '%s'",
                campaign_call_id,
                campaign_call.disposition_code,
            )
            return

        session = db.get(CampaignSession, campaign_call.session_id)
        if not session:
            log.warning("ACW expiry: CampaignSession %s not found", campaign_call.session_id)
            return

        now = datetime.now(UTC)

        # Auto-set disposition
        campaign_call.disposition_code = "timer_expired"
        campaign_call.acw_completed_at = now
        if campaign_call.acw_started_at is None:
            campaign_call.acw_started_at = now

        # Release inflight lock
        r.srem(
            INFLIGHT_KEY.format(campaign_call.campaign_id),
            str(campaign_call.campaign_recipient_id),
        )

        agent_state_set(r, session.agent_user_id, status=AgentStatus.idle.value)

        db.commit()
        db.refresh(session)

        log.info(
            "ACW expired for call %s (session %s) — auto-dispositioned as timer_expired",
            campaign_call_id,
            session.id,
        )

        if session.status == "active":
            try:
                dial_next(db, r, session)
            except Exception:
                log.exception("dial_next failed after ACW expiry for session %s", session.id)

    reset_rls_org_id(rls_token)


def _enable_keyspace_notifications(r: redis.Redis) -> None:
    try:
        current = r.config_get("notify-keyspace-events").get("notify-keyspace-events", "")
        # 'E' = keyspace events on, 'x' = expired events
        needs = set("Ex")
        if not needs.issubset(set(current)):
            new_val = "".join(sorted(set(current) | needs))
            r.config_set("notify-keyspace-events", new_val)
            log.info("Redis keyspace notifications set to: %s", new_val)
        else:
            log.info("Redis keyspace notifications already enabled: %s", current)
    except redis.ResponseError as exc:
        log.warning(
            "Could not enable Redis keyspace notifications: %s. "
            "Set notify-keyspace-events=Ex manually if ACW expiry does not work.",
            exc,
        )


def run() -> None:
    log.info("ACW worker starting…")
    r = get_redis()
    _enable_keyspace_notifications(r)

    # Use a separate pubsub connection (blocking)
    pubsub = r.pubsub()
    pubsub.psubscribe(EXPIRY_PATTERN)
    log.info("Subscribed to %s", EXPIRY_PATTERN)

    def _shutdown(sig, frame):  # noqa: ANN001
        log.info("ACW worker shutting down (signal %s)", sig)
        pubsub.punsubscribe()
        pubsub.close()
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    for message in pubsub.listen():
        if message["type"] != "pmessage":
            continue

        key: str = message["data"]
        if not key.startswith(ACW_KEY_PREFIX):
            continue

        # Key format: "acw:{org_id}:{campaign_call_id}"
        raw = key[len(ACW_KEY_PREFIX) :]
        parts = raw.split(":", 1)
        if len(parts) != 2:
            log.warning("ACW expiry: malformed key %r (expected acw:<org_id>:<call_id>)", key)
            continue
        try:
            org_id = uuid.UUID(parts[0])
            campaign_call_id = uuid.UUID(parts[1])
        except ValueError:
            log.warning("ACW expiry: unparseable UUIDs in key %r", key)
            continue

        log.info("ACW timer expired for campaign_call_id=%s org_id=%s", campaign_call_id, org_id)
        try:
            _handle_acw_expiry(org_id, campaign_call_id, r)
        except Exception:
            log.exception("Unhandled error handling ACW expiry for %s", campaign_call_id)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    run()
