from __future__ import annotations

from .conftest import ORG_HEADERS


def test_reports_summary_empty(client):
    r = client.get("/v1/reports/summary", headers=ORG_HEADERS)
    assert r.status_code == 200
    data = r.json()
    assert data["total_conversations"] == 0
    assert data["total_calls"] == 0
    assert data["tasks_open"] == 0
    assert data["messages_sent"] == 0
    assert data["messages_received"] == 0
    assert len(data["conversations_by_day"]) == 30


def test_reports_summary_counts_conversations(client):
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
    r = client.get("/v1/reports/summary", headers=ORG_HEADERS)
    assert r.status_code == 200
    data = r.json()
    assert data["total_conversations"] == 3
    assert data["conversations_open"] == 3
    assert data["conversations_resolved"] == 0


def test_reports_summary_period_days(client):
    r = client.get("/v1/reports/summary?days=7", headers=ORG_HEADERS)
    assert r.status_code == 200
    data = r.json()
    assert data["period_days"] == 7
    assert len(data["conversations_by_day"]) == 7


def test_reports_summary_counts_messages(client):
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
    client.post(
        "/v1/conversations/messages",
        json={"conversation_id": conv["id"], "body": "hey", "direction": "inbound"},
        headers=ORG_HEADERS,
    )
    r = client.get("/v1/reports/summary", headers=ORG_HEADERS)
    assert r.status_code == 200
    data = r.json()
    assert data["messages_sent"] == 1
    assert data["messages_received"] == 1


def test_reports_summary_isolates_orgs(client):
    import uuid

    other_org = {"X-Organization-Id": str(uuid.uuid4())}
    contact = client.post("/v1/contacts", json={"display_name": "Test"}, headers=ORG_HEADERS).json()
    client.post("/v1/conversations", json={"contact_id": contact["id"]}, headers=ORG_HEADERS)
    r = client.get("/v1/reports/summary", headers=other_org)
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
