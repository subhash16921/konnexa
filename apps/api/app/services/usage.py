"""Per-org usage counters for staff invoicing (FR-17, AD-9).

Aggregation queries over messages/calls with a daily Redis rollup — no event
pipeline. Unlike the entitlement cache this is display data, so every Redis
failure degrades to direct queries (fail-open).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.redis import get_redis
from app.models.ai import AIUsage
from app.models.calls import Call
from app.models.identity import Membership
from app.models.messaging import Message

log = logging.getLogger(__name__)

_ROLLUP_TTL_SECONDS = 86400  # daily rollup (AD-9)

DIRECTIONS = ("inbound", "outbound")


def _cache_key(org_id: uuid.UUID) -> str:
    # v2 (Story 2.4 added the ai section): bump on payload shape changes so a
    # stale rollup can't fail response validation after a deploy. UTC date —
    # the key must roll with the UTC month boundaries the summary is computed
    # in, not the container's TZ.
    return f"usage:v2:{org_id}:{datetime.now(UTC).date().isoformat()}"


def _month_starts(now: datetime) -> tuple[datetime, datetime]:
    """(mtd_start, last_month_start) — UTC month boundaries."""
    mtd = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last = (
        mtd.replace(year=mtd.year - 1, month=12)
        if mtd.month == 1
        else mtd.replace(month=mtd.month - 1)
    )
    return mtd, last


def _period(db: Session, org_id: uuid.UUID, start: datetime, end: datetime | None) -> dict:
    msg_q = (
        select(Message.channel_type, Message.direction, func.count(Message.id))
        .where(Message.organization_id == org_id, Message.created_at >= start)
        .group_by(Message.channel_type, Message.direction)
    )
    # All recorded durations count, regardless of call status: Twilio bills
    # connected legs and unconnected calls carry no duration — mirroring that
    # is the least surprising rule for pass-through invoicing.
    call_q = (
        select(Call.direction, func.coalesce(func.sum(Call.duration_seconds), 0))
        .where(Call.organization_id == org_id, Call.created_at >= start)
        .group_by(Call.direction)
    )
    # AI spend (Story 2.4, FR-8): same estimates the pipeline metered — one truth.
    ai_q = select(
        func.coalesce(func.sum(AIUsage.stt_seconds), 0),
        func.coalesce(func.sum(AIUsage.input_tokens + AIUsage.output_tokens), 0),
        func.coalesce(func.sum(AIUsage.cost_estimate), 0),
    ).where(AIUsage.organization_id == org_id, AIUsage.created_at >= start)

    if end is not None:
        msg_q = msg_q.where(Message.created_at < end)
        call_q = call_q.where(Call.created_at < end)
        ai_q = ai_q.where(AIUsage.created_at < end)

    messages: dict[str, dict[str, int]] = {}
    for channel, direction, count in db.execute(msg_q):
        messages.setdefault(channel, {d: 0 for d in DIRECTIONS})[direction] = count

    call_minutes = {d: 0 for d in DIRECTIONS}
    for direction, seconds in db.execute(call_q):
        call_minutes[direction] = round((seconds or 0) / 60, 1)

    stt_seconds, tokens, cost = db.execute(ai_q).one()
    ai = {
        "stt_minutes": round(float(stt_seconds or 0) / 60, 1),
        "tokens": int(tokens or 0),
        "cost_inr": round(float(cost or 0), 2),
    }

    return {"messages": messages, "call_minutes": call_minutes, "ai": ai}


def _compute(db: Session, org_id: uuid.UUID) -> dict:
    now = datetime.now(UTC)
    mtd_start, last_month_start = _month_starts(now)
    active_seats = (
        db.scalar(
            select(func.count(Membership.id)).where(
                Membership.organization_id == org_id, Membership.status == "active"
            )
        )
        or 0
    )
    return {
        "generated_at": now.isoformat(),
        "active_seats": active_seats,
        "mtd": _period(db, org_id, mtd_start, None),
        "last_month": _period(db, org_id, last_month_start, mtd_start),
    }


def org_usage_summary(db: Session, org_id: uuid.UUID, *, refresh: bool = False) -> dict:
    """MTD + last-month counters, served from the daily rollup when present."""
    key = _cache_key(org_id)

    if refresh:
        try:
            get_redis().delete(key)
        except Exception:  # noqa: BLE001 — display data: never fail on cache trouble
            log.warning("usage rollup bust failed for org %s", org_id)
    else:
        try:
            cached = get_redis().get(key)
            if cached is not None:
                return json.loads(cached)
        except Exception:  # noqa: BLE001
            log.warning("usage rollup read failed for org %s; computing directly", org_id)

    summary = _compute(db, org_id)

    try:
        get_redis().set(key, json.dumps(summary), ex=_ROLLUP_TTL_SECONDS)
    except Exception:  # noqa: BLE001
        log.warning("usage rollup write failed for org %s", org_id)

    return summary
