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
