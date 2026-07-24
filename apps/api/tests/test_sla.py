"""SLA engine: policy CRUD + gating, breach evaluation, first-response and
resolution timer population, and the team-aware breach report."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.security import create_access_token, hash_password
from app.models.crm import Contact
from app.models.identity import Membership, User
from app.models.messaging import Conversation, Message, SLAPolicy
from app.services.sla import evaluate

from .conftest import ORG_HEADERS, TEST_ORG_ID


def _contact(db):
    c = Contact(organization_id=TEST_ORG_ID, display_name="SLA Contact")
    db.add(c)
    db.commit()
    return c


def _headers(db, role):
    u = User(email=f"sla-{role}@t.example", full_name=role, password_hash=hash_password("x" * 10))
    db.add(u)
    db.flush()
    db.add(Membership(organization_id=TEST_ORG_ID, user_id=u.id, role=role, status="active"))
    db.commit()
    token = create_access_token(user_id=str(u.id), org_id=str(TEST_ORG_ID), role=role)
    return u, {"Authorization": f"Bearer {token}"}


def _conv(db, *, priority="normal", created_ago_min=0, first_response_at=None, resolved_at=None):
    c = Conversation(
        organization_id=TEST_ORG_ID,
        contact_id=_contact(db).id,
        channel_type="whatsapp",
        priority=priority,
        created_at=datetime.now(UTC) - timedelta(minutes=created_ago_min),
        first_response_at=first_response_at,
        resolved_at=resolved_at,
    )
    db.add(c)
    db.commit()
    return c


# ── Policy CRUD ──────────────────────────────────────────────────────────────


def test_policies_default_all_priorities(client, db, org):
    body = client.get("/v1/sla/policies", headers=ORG_HEADERS).json()
    assert [p["priority"] for p in body] == ["low", "normal", "high", "urgent"]
    assert all(p["first_response_minutes"] is None for p in body)


def test_set_policies_upsert_and_clear(client, db, org):
    r = client.put(
        "/v1/sla/policies",
        json={
            "policies": [
                {"priority": "urgent", "first_response_minutes": 15, "resolution_minutes": 120},
                {"priority": "high", "first_response_minutes": 60},
            ]
        },
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    by = {p["priority"]: p for p in r.json()}
    assert by["urgent"]["first_response_minutes"] == 15
    assert by["urgent"]["resolution_minutes"] == 120
    assert by["high"]["first_response_minutes"] == 60
    # clearing urgent (both null) removes the row
    client.put(
        "/v1/sla/policies",
        json={"policies": [{"priority": "urgent"}]},
        headers=ORG_HEADERS,
    )
    assert db.scalar(SLAPolicy.__table__.select().where(SLAPolicy.priority == "urgent")) is None


def test_policies_write_requires_admin(client, db, org):
    _u, agent_h = _headers(db, "agent")
    assert client.put("/v1/sla/policies", json={"policies": []}, headers=agent_h).status_code == 403


# ── Evaluation ───────────────────────────────────────────────────────────────


def test_evaluate_first_response_states(db, org):
    policy = SLAPolicy(organization_id=TEST_ORG_ID, priority="normal", first_response_minutes=30)
    now = datetime.now(UTC)
    # unanswered, within window → ok
    c = _conv(db, created_ago_min=10)
    assert evaluate(c, policy, now).first_response == "ok"
    # unanswered, past window → breached
    c = _conv(db, created_ago_min=45)
    assert evaluate(c, policy, now).first_response == "breached"
    # answered within window → met
    c = _conv(db, created_ago_min=45, first_response_at=now - timedelta(minutes=30))
    # created 45m ago, due 15m ago, answered 30m ago (i.e. 15m after create) → met
    assert evaluate(c, policy, now).first_response == "met"
    # answered late → breached
    c = _conv(db, created_ago_min=90, first_response_at=now - timedelta(minutes=10))
    assert evaluate(c, policy, now).first_response == "breached"


def test_evaluate_none_when_no_target(db, org):
    c = _conv(db, created_ago_min=1000)
    st = evaluate(c, None, datetime.now(UTC))
    assert st.first_response == "none" and st.resolution == "none"


# ── Timer population via the API ─────────────────────────────────────────────


def test_first_response_timer_set_on_reply(client, db, org):
    conv = _conv(db)
    # inbound first (so the reply counts as a response)
    db.add(
        Message(
            organization_id=TEST_ORG_ID,
            conversation_id=conv.id,
            direction="inbound",
            channel_type="whatsapp",
            body="hello?",
        )
    )
    db.commit()
    r = client.post(
        "/v1/conversations/messages",
        json={"conversation_id": str(conv.id), "direction": "outbound", "body": "hi!"},
        headers=ORG_HEADERS,
    )
    assert r.status_code in (200, 201), r.text
    db.refresh(conv)
    assert conv.first_response_at is not None


def test_first_response_not_set_without_inbound(client, db, org):
    conv = _conv(db)
    client.post(
        "/v1/conversations/messages",
        json={"conversation_id": str(conv.id), "direction": "outbound", "body": "proactive"},
        headers=ORG_HEADERS,
    )
    db.refresh(conv)
    assert conv.first_response_at is None  # no prior inbound → not a "response"


def test_resolved_at_set_on_resolve(client, db, org):
    conv = _conv(db)
    r = client.patch(
        f"/v1/conversations/{conv.id}",
        json={"status": "resolved"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    db.refresh(conv)
    assert conv.resolved_at is not None
    # reopening clears it
    client.patch(f"/v1/conversations/{conv.id}", json={"status": "open"}, headers=ORG_HEADERS)
    db.refresh(conv)
    assert conv.resolved_at is None


# ── Report ───────────────────────────────────────────────────────────────────


def test_sla_report_counts_and_gate(client, db, org):
    db.add(SLAPolicy(organization_id=TEST_ORG_ID, priority="normal", first_response_minutes=30))
    db.commit()
    _conv(db, created_ago_min=10)  # ok
    _conv(db, created_ago_min=60)  # breached (unanswered)
    _conv(db, created_ago_min=60, first_response_at=datetime.now(UTC) - timedelta(minutes=40))

    body = client.get("/v1/reports/sla", headers=ORG_HEADERS).json()
    assert body["considered"] == 3
    assert body["first_response_breached"] == 1
    assert body["first_response_at_risk"] == 1

    _u, agent_h = _headers(db, "agent")
    assert client.get("/v1/reports/sla", headers=agent_h).status_code == 403
