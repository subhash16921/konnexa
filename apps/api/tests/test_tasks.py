from __future__ import annotations

import uuid

from .conftest import ORG_HEADERS


def _make_contact(client):
    return client.post(
        "/v1/contacts", json={"display_name": "Test Contact"}, headers=ORG_HEADERS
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


def test_update_task_fields(client):
    created = client.post("/v1/tasks", json={"title": "Original title"}, headers=ORG_HEADERS).json()
    r = client.patch(
        f"/v1/tasks/{created['id']}",
        json={"title": "Updated title", "priority": "high"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["title"] == "Updated title"
    assert data["priority"] == "high"


def test_update_task_status_via_patch(client):
    """PATCH /tasks/{id} with status=completed must persist status and set completed_at."""
    created = client.post("/v1/tasks", json={"title": "Bulk done"}, headers=ORG_HEADERS).json()
    r = client.patch(
        f"/v1/tasks/{created['id']}",
        json={"status": "completed"},
        headers=ORG_HEADERS,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "completed"
    assert data["completed_at"] is not None


def test_delete_task(client):
    created = client.post("/v1/tasks", json={"title": "To delete"}, headers=ORG_HEADERS).json()
    r = client.delete(f"/v1/tasks/{created['id']}", headers=ORG_HEADERS)
    assert r.status_code == 204
    assert client.get(f"/v1/tasks/{created['id']}", headers=ORG_HEADERS).status_code == 404


def test_delete_task_not_found(client):
    r = client.delete(f"/v1/tasks/{uuid.uuid4()}", headers=ORG_HEADERS)
    assert r.status_code == 404


def test_list_tasks_filter_by_status(client):
    client.post("/v1/tasks", json={"title": "Open task"}, headers=ORG_HEADERS)
    created = client.post("/v1/tasks", json={"title": "Done task"}, headers=ORG_HEADERS).json()
    client.patch(
        f"/v1/tasks/{created['id']}/status", json={"status": "completed"}, headers=ORG_HEADERS
    )
    r = client.get("/v1/tasks?status=completed", headers=ORG_HEADERS)
    assert r.status_code == 200
    titles = [t["title"] for t in r.json()]
    assert "Done task" in titles
    assert "Open task" not in titles


def test_list_tasks_filter_by_priority(client):
    client.post(
        "/v1/tasks", json={"title": "Normal task", "priority": "normal"}, headers=ORG_HEADERS
    )
    client.post("/v1/tasks", json={"title": "High task", "priority": "high"}, headers=ORG_HEADERS)
    r = client.get("/v1/tasks?priority=high", headers=ORG_HEADERS)
    assert r.status_code == 200
    titles = [t["title"] for t in r.json()]
    assert "High task" in titles
    assert "Normal task" not in titles


def test_list_tasks_resolves_contact_display_name(client):
    # The UI's contacts list is paginated — without a server-resolved name,
    # tasks for contacts past page one rendered a bare UUID prefix.
    contact = _make_contact(client)
    client.post(
        "/v1/tasks",
        json={"title": "Call back", "contact_id": contact["id"]},
        headers=ORG_HEADERS,
    )
    rows = client.get("/v1/tasks", headers=ORG_HEADERS).json()
    task = next(t for t in rows if t["contact_id"] == contact["id"])
    assert task["contact_display_name"] == "Test Contact"

    # Cache-hit responses must carry the name too (dumped dict round-trip).
    rows_cached = client.get("/v1/tasks", headers=ORG_HEADERS).json()
    task_cached = next(t for t in rows_cached if t["contact_id"] == contact["id"])
    assert task_cached["contact_display_name"] == "Test Contact"
