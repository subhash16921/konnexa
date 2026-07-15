"""After-hours WhatsApp auto-reply (ID-37).

Unit tests for the business-hours window math plus webhook-level integration:
outside hours → exactly one reply per conversation (Redis NX dedupe), inside
hours / disabled / Redis-down → none, and the webhook always 204s.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import fakeredis
import pytest

from app.services import auto_reply
from app.services.twilio import SentMessage


def _org_stub(
    *,
    timezone="Asia/Kolkata",
    start=540,  # 09:00
    end=1140,  # 19:00
    days="123456",
):
    class _O:
        pass

    o = _O()
    o.timezone = timezone
    o.business_hours_start = start
    o.business_hours_end = end
    o.business_days = days
    return o


# ── window math ───────────────────────────────────────────────────────────────


def test_within_hours_weekday_daytime():
    # 2026-07-15 is a Wednesday; 12:00 IST == 06:30 UTC.
    now = datetime(2026, 7, 15, 6, 30, tzinfo=UTC)
    assert auto_reply.is_within_business_hours(_org_stub(), now) is True


def test_outside_hours_weekday_night():
    # 23:00 IST == 17:30 UTC — after the 19:00 close.
    now = datetime(2026, 7, 15, 17, 30, tzinfo=UTC)
    assert auto_reply.is_within_business_hours(_org_stub(), now) is False


def test_outside_hours_on_non_working_day():
    # 2026-07-19 is a Sunday (day 7, not in "123456"), midday IST.
    now = datetime(2026, 7, 19, 6, 30, tzinfo=UTC)
    assert auto_reply.is_within_business_hours(_org_stub(), now) is False


def test_overnight_window_wraps_midnight():
    # Window 22:00 → 06:00. 23:30 IST (18:00 UTC) is inside it.
    org = _org_stub(start=1320, end=360, days="1234567")
    now = datetime(2026, 7, 15, 18, 0, tzinfo=UTC)
    assert auto_reply.is_within_business_hours(org, now) is True
    # 12:00 IST is outside the overnight window.
    midday = datetime(2026, 7, 15, 6, 30, tzinfo=UTC)
    assert auto_reply.is_within_business_hours(org, midday) is False


def test_unknown_timezone_falls_back_to_utc():
    org = _org_stub(timezone="Not/AZone", days="1234567")
    # 12:00 UTC — inside the default 09:00–19:00 window read as UTC.
    now = datetime(2026, 7, 15, 12, 0, tzinfo=UTC)
    assert auto_reply.is_within_business_hours(org, now) is True


# ── webhook integration ───────────────────────────────────────────────────────


def _seed_whatsapp_account(db, org_id, number="+16168982171"):
    from app.models.messaging import ChannelAccount

    account = ChannelAccount(
        organization_id=org_id,
        channel_type="whatsapp",
        provider="twilio",
        provider_account_id=number,
        status="active",
    )
    db.add(account)
    db.commit()
    return account


def _inbound(client, sid, from_number="+919876543210"):
    return client.post(
        "/v1/webhooks/twilio",
        data={
            "MessageSid": sid,
            "From": f"whatsapp:{from_number}",
            "To": "whatsapp:+16168982171",
            "Body": "Hi, are you open?",
        },
    )


@pytest.fixture
def after_hours_org(db, org):
    """Enable auto-reply and pin the window so 'now' is always outside it."""
    org.auto_reply_enabled = True
    org.auto_reply_message = "We're offline — back at 9am."
    # Zero-width window on no days: every moment is after-hours.
    org.business_days = ""
    db.commit()
    return org


@pytest.fixture
def autoreply_redis(monkeypatch):
    r = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(auto_reply, "get_redis", lambda: r)
    return r


def test_after_hours_reply_sent_once_per_conversation(client, db, after_hours_org, autoreply_redis):
    from sqlalchemy import select

    from app.models.messaging import Message

    _seed_whatsapp_account(db, after_hours_org.id)
    with patch.object(
        auto_reply.twilio_svc,
        "send_whatsapp",
        return_value=SentMessage(provider_message_id="SM-auto-1", status="queued"),
    ) as send:
        assert _inbound(client, "SM-in-1").status_code == 204
        assert _inbound(client, "SM-in-2").status_code == 204

    # One send despite two inbound messages (NX dedupe), correct addressing.
    assert send.call_count == 1
    assert send.call_args.kwargs["to_number"] == "+919876543210"
    assert send.call_args.kwargs["body"] == "We're offline — back at 9am."

    db.expire_all()
    outbound = db.scalars(
        select(Message).where(
            Message.organization_id == after_hours_org.id, Message.direction == "outbound"
        )
    ).all()
    assert len(outbound) == 1
    assert outbound[0].provider_message_id == "SM-auto-1"


def test_no_reply_inside_business_hours(client, db, after_hours_org, autoreply_redis):
    after_hours_org.business_days = "1234567"
    after_hours_org.business_hours_start = 0
    after_hours_org.business_hours_end = 1439  # window ≈ always open
    db.commit()

    _seed_whatsapp_account(db, after_hours_org.id)
    with patch.object(auto_reply.twilio_svc, "send_whatsapp") as send:
        assert _inbound(client, "SM-in-3").status_code == 204
    send.assert_not_called()


def test_no_reply_when_disabled(client, db, org, autoreply_redis):
    _seed_whatsapp_account(db, org.id)  # org fixture: auto_reply_enabled defaults False
    with patch.object(auto_reply.twilio_svc, "send_whatsapp") as send:
        assert _inbound(client, "SM-in-4").status_code == 204
    send.assert_not_called()


def test_redis_down_fails_closed_and_webhook_still_204s(client, db, after_hours_org, monkeypatch):
    class _Boom:
        def set(self, *a, **k):
            raise ConnectionError("redis down")

    monkeypatch.setattr(auto_reply, "get_redis", lambda: _Boom())
    _seed_whatsapp_account(db, after_hours_org.id)
    with patch.object(auto_reply.twilio_svc, "send_whatsapp") as send:
        assert _inbound(client, "SM-in-5").status_code == 204
    send.assert_not_called()


def test_send_failure_never_breaks_ingestion(client, db, after_hours_org, autoreply_redis):
    from sqlalchemy import select

    from app.models.messaging import Message

    _seed_whatsapp_account(db, after_hours_org.id)
    with patch.object(
        auto_reply.twilio_svc, "send_whatsapp", side_effect=RuntimeError("twilio 500")
    ):
        assert _inbound(client, "SM-in-6").status_code == 204

    db.expire_all()
    inbound = db.scalars(
        select(Message).where(
            Message.organization_id == after_hours_org.id, Message.direction == "inbound"
        )
    ).all()
    assert len(inbound) == 1  # the customer's message still landed


def test_2359_end_means_through_end_of_day(after_hours_org):
    # end=1439 with an exclusive comparison excluded minute 1439 — an org set
    # to 00:00–23:59 auto-replied nightly at 23:59 (and CI flaked in exactly
    # that minute). 23:59 end now means "through end of day".
    from datetime import datetime
    from zoneinfo import ZoneInfo

    after_hours_org.business_days = "1234567"
    after_hours_org.business_hours_start = 0
    after_hours_org.business_hours_end = 1439

    last_minute = datetime(2026, 7, 15, 23, 59, 30, tzinfo=ZoneInfo(after_hours_org.timezone))
    assert auto_reply.is_within_business_hours(after_hours_org, now=last_minute)
