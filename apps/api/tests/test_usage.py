"""Per-org usage counters for invoicing (Story 1.5, FR-17, AD-9).

Aggregation queries over messages/calls with a daily Redis rollup — exact
counts against seeded traffic; cache behavior; fail-open on Redis trouble.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.security import create_platform_token, hash_platform_password
from app.models.calls import Call
from app.models.crm import Contact
from app.models.identity import Membership, Organization, PlatformUser, User
from app.models.messaging import Conversation, Message


@pytest.fixture(autouse=True)
def _usage_fake_redis(monkeypatch):
    import fakeredis

    from app.services import usage as _usage

    r = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(_usage, "get_redis", lambda: r)
    return r


@pytest.fixture
def sales_user(db):
    u = PlatformUser(
        email="usage-sales@example.com",
        full_name="Usage Sales",
        password_hash=hash_platform_password("sales-password-456"),
        platform_role="sales",
    )
    db.add(u)
    db.commit()
    return u


def _headers(user: PlatformUser) -> dict:
    token = create_platform_token(user_id=str(user.id), role=user.platform_role, email=user.email)
    return {"Authorization": f"Bearer {token}"}


def _mtd_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@pytest.fixture
def traffic_org(db, org):
    """Org with known traffic across this month, last month, and older.

    The shared conftest org gets its own decoy traffic so the exact-count
    assertions double as a cross-org isolation proof.
    """
    decoy_contact = Contact(organization_id=org.id, display_name="Decoy")
    db.add(decoy_contact)
    db.flush()
    decoy_convo = Conversation(
        organization_id=org.id, contact_id=decoy_contact.id, channel_type="sms"
    )
    db.add(decoy_convo)
    db.flush()
    db.add(
        Message(
            organization_id=org.id,
            conversation_id=decoy_convo.id,
            channel_type="sms",
            direction="outbound",
            body="decoy",
        )
    )
    db.add(
        Call(
            organization_id=org.id,
            direction="outbound",
            status="completed",
            duration_seconds=3600,
        )
    )

    o = Organization(name="Usage Org", slug="usage-org")
    db.add(o)
    db.flush()

    user = User(email="agent@usage.example", full_name="Agent", password_hash="x")
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=o.id, user_id=user.id, role="agent", status="active"))
    inactive = User(email="gone@usage.example", full_name="Gone", password_hash="x")
    db.add(inactive)
    db.flush()
    db.add(Membership(organization_id=o.id, user_id=inactive.id, role="agent", status="inactive"))

    contact = Contact(organization_id=o.id, display_name="C")
    db.add(contact)
    db.flush()
    convo = Conversation(organization_id=o.id, contact_id=contact.id, channel_type="whatsapp")
    db.add(convo)
    db.flush()

    mtd = _mtd_start()
    in_this = mtd + timedelta(days=0, hours=3)
    in_last = mtd - timedelta(days=10)
    older = mtd - timedelta(days=70)

    def msg(channel, direction, at):
        db.add(
            Message(
                organization_id=o.id,
                conversation_id=convo.id,
                channel_type=channel,
                direction=direction,
                body="x",
                created_at=at,
            )
        )

    # this month: 2 wa out, 1 wa in, 1 sms out
    msg("whatsapp", "outbound", in_this)
    msg("whatsapp", "outbound", in_this)
    msg("whatsapp", "inbound", in_this)
    msg("sms", "outbound", in_this)
    # last month: 1 wa out, 2 sms in
    msg("whatsapp", "outbound", in_last)
    msg("sms", "inbound", in_last)
    msg("sms", "inbound", in_last)
    # older: never counted
    msg("sms", "outbound", older)

    def call(direction, dur, at):
        db.add(
            Call(
                organization_id=o.id,
                direction=direction,
                status="completed",
                duration_seconds=dur,
                created_at=at,
            )
        )

    # this month: outbound 90s + 30s (=2.0 min), inbound 60s + NULL (=1.0 min)
    call("outbound", 90, in_this)
    call("outbound", 30, in_this)
    call("inbound", 60, in_this)
    call("inbound", None, in_this)
    # last month: outbound 600s (=10.0 min)
    call("outbound", 600, in_last)
    # older: ignored
    call("inbound", 999, older)

    db.commit()
    return o


def _get(client, headers, org_id, refresh=False):
    q = "?refresh=true" if refresh else ""
    return client.get(f"/internal/platform/orgs/{org_id}/usage{q}", headers=headers)


def test_usage_exact_counts(client, sales_user, traffic_org):
    resp = _get(client, _headers(sales_user), traffic_org.id)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["active_seats"] == 1
    assert body["generated_at"]  # staleness indicator for the invoicing panel

    mtd = body["mtd"]
    assert mtd["messages"]["whatsapp"] == {"inbound": 1, "outbound": 2}
    assert mtd["messages"]["sms"] == {"inbound": 0, "outbound": 1}
    assert mtd["call_minutes"] == {"inbound": 1.0, "outbound": 2.0}

    last = body["last_month"]
    assert last["messages"]["whatsapp"] == {"inbound": 0, "outbound": 1}
    assert last["messages"]["sms"] == {"inbound": 2, "outbound": 0}
    assert last["call_minutes"] == {"inbound": 0, "outbound": 10.0}


def test_usage_served_from_daily_rollup(client, sales_user, db, traffic_org):
    headers = _headers(sales_user)
    first = _get(client, headers, traffic_org.id).json()

    # new traffic after the rollup is invisible until refresh/expiry
    db.add(
        Call(
            organization_id=traffic_org.id,
            direction="outbound",
            status="completed",
            duration_seconds=6000,
            created_at=datetime.now(UTC),
        )
    )
    db.commit()

    cached = _get(client, headers, traffic_org.id).json()
    assert cached == first

    fresh = _get(client, headers, traffic_org.id, refresh=True).json()
    assert fresh["mtd"]["call_minutes"]["outbound"] == pytest.approx(102.0)


def test_usage_fail_open_without_redis(client, sales_user, traffic_org, monkeypatch):
    from app.services import usage as _usage

    class Boom:
        def __getattr__(self, _):
            raise ConnectionError("redis down")

    monkeypatch.setattr(_usage, "get_redis", lambda: Boom())
    resp = _get(client, _headers(sales_user), traffic_org.id)
    assert resp.status_code == 200
    assert resp.json()["mtd"]["call_minutes"]["outbound"] == 2.0


def test_usage_org_guards(client, sales_user):
    import uuid

    headers = _headers(sales_user)
    assert _get(client, headers, "not-a-uuid").status_code == 400
    assert _get(client, headers, uuid.uuid4()).status_code == 404


def test_usage_requires_staff_token(client, traffic_org):
    assert _get(client, {}, traffic_org.id).status_code == 401
