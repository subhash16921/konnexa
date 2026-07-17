from __future__ import annotations

import pytest

from .conftest import ORG_HEADERS


def _role_headers(db, org, role, name):
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    user = User(
        email=f"{name}@{org.slug}.example",
        full_name=name,
        password_hash=hash_password("x" * 10),
    )
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role=role, status="active"))
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(org.id), role=role)
    return user, {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def owner_headers(db, org):
    """Summary is role-scoped now — header-only auth no longer suffices."""
    return _role_headers(db, org, "owner", "owner-rep")[1]


def test_reports_summary_empty(client, owner_headers):
    r = client.get("/v1/reports/summary", headers=owner_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["total_conversations"] == 0
    assert data["total_calls"] == 0
    assert data["tasks_open"] == 0
    assert data["messages_sent"] == 0
    assert data["messages_received"] == 0
    assert len(data["conversations_by_day"]) == 30


def test_reports_summary_counts_conversations(client, owner_headers):
    # Three DISTINCT contacts: create_conversation now reuses the open thread
    # per contact+channel, so same-contact repeats would collapse into one.
    for i in range(3):
        contact = client.post(
            "/v1/contacts", json={"display_name": f"Test {i}"}, headers=ORG_HEADERS
        ).json()
        client.post(
            "/v1/conversations",
            json={"contact_id": contact["id"]},
            headers=ORG_HEADERS,
        )
    r = client.get("/v1/reports/summary", headers=owner_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["total_conversations"] == 3
    assert data["conversations_open"] == 3
    assert data["conversations_resolved"] == 0


def test_reports_summary_period_days(client, owner_headers):
    r = client.get("/v1/reports/summary?days=7", headers=owner_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["period_days"] == 7
    assert len(data["conversations_by_day"]) == 7


def test_reports_summary_counts_messages(client, db, org, owner_headers):
    contact = client.post("/v1/contacts", json={"display_name": "Test"}, headers=ORG_HEADERS).json()
    conv = client.post(
        "/v1/conversations",
        json={"contact_id": contact["id"]},
        headers=ORG_HEADERS,
    ).json()
    client.post(
        "/v1/conversations/messages",
        json={"conversation_id": conv["id"], "body": "hi", "direction": "outbound"},
        headers=ORG_HEADERS,
    )
    # Inbound is webhook-only at the API now — seed the received message directly.
    from app.models.messaging import Message

    db.add(
        Message(
            organization_id=org.id,
            conversation_id=conv["id"],
            direction="inbound",
            channel_type="whatsapp",
            body="hey",
            status="received",
        )
    )
    db.commit()
    r = client.get("/v1/reports/summary", headers=owner_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["messages_sent"] == 1
    assert data["messages_received"] == 1


def test_reports_summary_isolates_orgs(client, db):
    import uuid

    from app.models.identity import Organization

    other = Organization(id=uuid.uuid4(), name="Other", slug=f"other-{uuid.uuid4().hex[:6]}")
    db.add(other)
    db.commit()
    _user, other_headers = _role_headers(db, other, "owner", "owner-iso")
    contact = client.post("/v1/contacts", json={"display_name": "Test"}, headers=ORG_HEADERS).json()
    client.post("/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS)
    r = client.get("/v1/reports/summary", headers=other_headers)
    assert r.status_code == 200
    assert r.json()["total_conversations"] == 0


def test_agent_report_attributes_activity_per_agent(client, db, org):
    import uuid as _uuid
    from datetime import UTC, datetime

    from app.models.calls import Call
    from app.models.crm import Contact, Task
    from app.models.identity import Membership, User
    from app.models.messaging import Conversation, Message

    agent = User(email=f"agent-{_uuid.uuid4().hex[:6]}@x.com", full_name="Asha Agent")
    idle = User(email=f"idle-{_uuid.uuid4().hex[:6]}@x.com", full_name="Idle Ivan")
    db.add_all([agent, idle])
    db.flush()
    db.add_all(
        [
            Membership(organization_id=org.id, user_id=agent.id, role="agent", status="active"),
            Membership(organization_id=org.id, user_id=idle.id, role="agent", status="active"),
        ]
    )
    contact = Contact(organization_id=org.id, display_name="C")
    db.add(contact)
    db.flush()
    db.add(
        Call(
            organization_id=org.id,
            direction="outbound",
            call_type="webrtc",
            status="completed",
            duration_seconds=120,
            agent_user_id=agent.id,
            started_at=datetime.now(UTC),
        )
    )
    conv = Conversation(
        organization_id=org.id,
        contact_id=contact.id,
        channel_type="whatsapp",
        status="resolved",
        assigned_to_user_id=agent.id,
    )
    db.add(conv)
    db.flush()
    db.add(
        Message(
            organization_id=org.id,
            conversation_id=conv.id,
            direction="outbound",
            channel_type="whatsapp",
            body="hi",
        )
    )
    db.add(
        Task(
            organization_id=org.id,
            title="Follow up",
            status="completed",
            completed_at=datetime.now(UTC),
            assigned_to_user_id=agent.id,
        )
    )
    # Supervisor+ only: mint a supervisor token for the report caller.
    from app.core.security import create_access_token, hash_password

    boss = User(
        email=f"boss-{_uuid.uuid4().hex[:6]}@x.com",
        full_name="Boss",
        password_hash=hash_password("x" * 10),
    )
    db.add(boss)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=boss.id, role="supervisor", status="active"))
    db.commit()
    boss_token = create_access_token(user_id=str(boss.id), org_id=str(org.id), role="supervisor")
    boss_headers = {"Authorization": f"Bearer {boss_token}"}

    rows = client.get("/v1/reports/agents", headers=boss_headers).json()
    by_name = {r["full_name"]: r for r in rows}
    asha = by_name["Asha Agent"]
    assert asha["calls_made"] == 1
    assert asha["call_minutes"] == 2
    assert asha["messages_sent"] == 1
    assert asha["conversations_resolved"] == 1
    assert asha["tasks_completed"] == 1
    ivan = by_name["Idle Ivan"]
    assert ivan["calls_made"] == 0 and ivan["messages_sent"] == 0


def test_agent_report_denied_to_agents(client, db, org):
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    agent = User(
        email=f"peon-{__import__('uuid').uuid4().hex[:6]}@x.com",
        full_name="Peon",
        password_hash=hash_password("x" * 10),
    )
    db.add(agent)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=agent.id, role="agent", status="active"))
    db.commit()
    agent_token = create_access_token(user_id=str(agent.id), org_id=str(org.id), role="agent")
    headers = {"Authorization": f"Bearer {agent_token}"}
    assert client.get("/v1/reports/agents", headers=headers).status_code == 403


def test_summary_and_dashboard_are_personal_for_agents(client, db, org):
    # "Agents must only see their calls and their stats": summary and dashboard
    # count MY calls, MY assigned conversations/tasks, MY messages — while a
    # supervisor keeps the org-wide numbers.
    import uuid as _uuid
    from datetime import UTC, datetime

    from app.models.calls import Call
    from app.models.crm import Contact, Task
    from app.models.messaging import Conversation, Message

    me, my_headers = _role_headers(db, org, "agent", "agent-me")
    other, _ = _role_headers(db, org, "agent", "agent-other")
    _boss, boss_headers = _role_headers(db, org, "supervisor", "boss-rep")

    contact = Contact(organization_id=org.id, display_name="C")
    db.add(contact)
    db.flush()
    now = datetime.now(UTC)
    for agent in (me, other):
        db.add(
            Call(
                organization_id=org.id,
                direction="outbound",
                call_type="webrtc",
                status="completed",
                agent_user_id=agent.id,
                started_at=now,
            )
        )
        conv = Conversation(
            organization_id=org.id,
            contact_id=contact.id,
            channel_type="whatsapp" if agent is me else "sms",
            status="open",
            assigned_to_user_id=agent.id,
        )
        db.add(conv)
        db.flush()
        db.add(
            Message(
                organization_id=org.id,
                conversation_id=conv.id,
                direction="outbound",
                channel_type=conv.channel_type,
                body="hi",
                sender_user_id=agent.id,
            )
        )
        db.add(
            Task(
                organization_id=org.id,
                title=f"t-{_uuid.uuid4().hex[:4]}",
                status="open",
                # "now" is always inside today's org-timezone window; +1h can
                # cross the local midnight and vanish from tasks_due_today.
                due_at=now,
                assigned_to_user_id=agent.id,
            )
        )
    db.commit()

    mine = client.get("/v1/reports/summary", headers=my_headers).json()
    assert mine["total_calls"] == 1
    assert mine["total_conversations"] == 1
    assert mine["tasks_open"] == 1
    assert mine["messages_sent"] == 1

    boss = client.get("/v1/reports/summary", headers=boss_headers).json()
    assert boss["total_calls"] == 2
    assert boss["total_conversations"] == 2

    my_dash = client.get("/v1/dashboard/stats", headers=my_headers).json()
    assert my_dash == {
        "open_conversations": 1,
        "tasks_due_today": 1,
        "calls_today": 1,
        "messages_today": 1,
    }
    boss_dash = client.get("/v1/dashboard/stats", headers=boss_headers).json()
    assert boss_dash["calls_today"] == 2 and boss_dash["open_conversations"] == 2


# ── Phase 3: custom ranges + raw export ──────────────────────────────────────


def test_summary_custom_date_range(client, db, org, owner_headers):
    from datetime import UTC, datetime, timedelta

    from app.models.calls import Call

    now = datetime.now(UTC)
    # One call 200 days ago, one 5 days ago.
    for age in (200, 5):
        db.add(
            Call(
                organization_id=org.id,
                direction="outbound",
                call_type="webrtc",
                status="completed",
                started_at=now - timedelta(days=age),
            )
        )
    db.commit()

    # Default 30 days → only the recent call.
    assert (
        client.get("/v1/reports/summary?days=30", headers=owner_headers).json()["total_calls"] == 1
    )
    # Wide range (365) → both.
    assert (
        client.get("/v1/reports/summary?days=365", headers=owner_headers).json()["total_calls"] == 2
    )
    # Explicit historical window catches the old one and excludes the recent one.
    frm = (now - timedelta(days=210)).date().isoformat()
    to = (now - timedelta(days=190)).date().isoformat()
    body = client.get(
        f"/v1/reports/summary?from_date={frm}&to_date={to}", headers=owner_headers
    ).json()
    assert body["total_calls"] == 1 and body["scope"] == "org"


def test_raw_calls_csv_export_role_scoped(client, db, org, owner_headers):
    from datetime import UTC, datetime

    from app.core.security import create_access_token, hash_password
    from app.models.calls import Call
    from app.models.identity import Membership, User

    agent = User(
        email=f"agent-exp@{org.slug}.example", full_name="A", password_hash=hash_password("x" * 10)
    )
    db.add(agent)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=agent.id, role="agent"))
    db.add(
        Call(
            organization_id=org.id,
            direction="outbound",
            call_type="webrtc",
            status="completed",
            to_number="+919812345678",
            agent_user_id=agent.id,
            started_at=datetime.now(UTC),
        )
    )
    other = User(
        email=f"other-exp@{org.slug}.example", full_name="O", password_hash=hash_password("x" * 10)
    )
    db.add(other)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=other.id, role="agent"))
    db.add(
        Call(
            organization_id=org.id,
            direction="outbound",
            call_type="webrtc",
            status="completed",
            to_number="+911110002222",
            agent_user_id=other.id,
            started_at=datetime.now(UTC),
        )
    )
    db.commit()
    agent_token = create_access_token(user_id=str(agent.id), org_id=str(org.id), role="agent")
    agent_h = {"Authorization": f"Bearer {agent_token}"}

    # Owner export: CSV with both calls.
    r = client.get("/v1/reports/calls.csv", headers=owner_headers)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "+919812345678" in r.text and "+911110002222" in r.text

    # Agent export: only their own attributed call.
    ra = client.get("/v1/reports/calls.csv", headers=agent_h)
    assert "+919812345678" in ra.text and "+911110002222" not in ra.text
