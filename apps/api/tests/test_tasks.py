from __future__ import annotations

import uuid

from .conftest import ORG_HEADERS


def _make_contact(client):
    return client.post(
        "/v1/contacts", json={"display_name": "Test Patient"}, headers=ORG_HEADERS
    ).json()


def test_list_tasks_empty(client):
    r = client.get("/v1/tasks", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json() == []


def test_create_task_minimal(client):
    r = client.post("/v1/tasks", json={"title": "Follow up call"}, headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["title"] == "Follow up call"
    assert data["status"] == "open"
    assert data["priority"] == "normal"


def test_create_task_with_contact_and_due(client):
    contact = _make_contact(client)
    payload = {
        "title": "Send invoice",
        "contact_id": contact["id"],
        "priority": "high",
        "due_at": "2026-06-01T10:00:00+05:30",
    }
    r = client.post("/v1/tasks", json=payload, headers=ORG_HEADERS)
    assert r.status_code == 201
    data = r.json()
    assert data["contact_id"] == contact["id"]
    assert data["priority"] == "high"


def test_get_task_by_id(client):
    created = client.post("/v1/tasks", json={"title": "Check-in call"}, headers=ORG_HEADERS).json()
    r = client.get(f"/v1/tasks/{created['id']}", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert r.json()["id"] == created["id"]


def test_get_task_not_found(client):
    r = client.get(f"/v1/tasks/{uuid.uuid4()}", headers=ORG_HEADERS)
    assert r.status_code == 404


def test_update_task_status_to_completed(client):
    created = client.post("/v1/tasks", json={"title": "Reminder call"}, headers=ORG_HEADERS).json()
    r = client.patch(
        f"/v1/tasks/{created['id']}/status",
        json={"status": "completed"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "completed"
    assert data["completed_at"] is not None


def test_update_task_status_reopen(client):
    created = client.post("/v1/tasks", json={"title": "Reopen test"}, headers=ORG_HEADERS).json()
    client.patch(
        f"/v1/tasks/{created['id']}/status", json={"status": "completed"}, headers=ORG_HEADERS
    )
    r = client.patch(
        f"/v1/tasks/{created['id']}/status", json={"status": "open"}, headers=ORG_HEADERS
    )
    assert r.status_code == 200
    assert r.json()["status"] == "open"
    assert r.json()["completed_at"] is None


def test_update_task_status_not_found(client):
    r = client.patch(
        f"/v1/tasks/{uuid.uuid4()}/status", json={"status": "completed"}, headers=ORG_HEADERS
    )
    assert r.status_code == 404
