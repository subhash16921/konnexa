"""Conversations + Tasks keyset 'Load more' — X-Next-Cursor + ?after paging (ID-32).

Mirrors tests/test_contacts_pagination.py (ID-31) for the two remaining list
surfaces. Rows are created under a dedicated org (not the shared TEST_ORG_ID)
so these tests are immune to rows other test files commit — the suite engine
is session-scoped with no per-test truncation.

Conversations sort by (last_message_at DESC NULLS LAST, id DESC) — all rows
here have NULL last_message_at, exercising the nulls-section cursor. Tasks
sort by (due_at ASC NULLS LAST, created_at DESC, id DESC).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models.identity import Organization


@pytest.fixture
def iso_headers(db) -> dict[str, str]:
    """Owner-token headers for a fresh, empty organization owned by this test
    (list/create endpoints are role-scoped now — header-only auth 401s)."""
    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership, User

    org = Organization(id=uuid.uuid4(), name="Paging Org", slug=f"paging-{uuid.uuid4().hex[:8]}")
    db.add(org)
    db.flush()
    owner = User(
        email=f"owner@{org.slug}.example",
        full_name="Paging Owner",
        password_hash=hash_password("x" * 10),
    )
    db.add(owner)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=owner.id, role="owner"))
    db.commit()
    token = create_access_token(user_id=str(owner.id), org_id=str(org.id), role="owner")
    return {
        "X-Organization-Id": str(org.id),
        "Authorization": f"Bearer {token}",
    }


def _seed_conversations(client, headers: dict, n: int) -> None:
    for i in range(n):
        c = client.post(
            "/v1/contacts", json={"display_name": f"Conv Contact {i:02d}"}, headers=headers
        )
        assert c.status_code == 201
        r = client.post(
            "/v1/conversations",
            json={"contact_id": c.json()["id"], "channel_type": "whatsapp"},
            headers=headers,
        )
        assert r.status_code == 201, r.text


def _seed_tasks(client, headers: dict, n: int) -> None:
    base = datetime.now(UTC) + timedelta(days=1)
    for i in range(n):
        r = client.post(
            "/v1/tasks",
            json={"title": f"Task {i:02d}", "due_at": (base + timedelta(hours=i)).isoformat()},
            headers=headers,
        )
        assert r.status_code == 201, r.text


def _page_through(client, headers: dict, path: str, limit: int, expected_total: int) -> None:
    first = client.get(f"{path}?limit={limit}", headers=headers)
    assert first.status_code == 200
    rows = first.json()
    assert len(rows) == limit
    cursor = first.headers.get("X-Next-Cursor")
    assert cursor, "full first page must emit a cursor"

    seen = [row["id"] for row in rows]
    while cursor:
        nxt = client.get(f"{path}?limit={limit}&after={cursor}", headers=headers)
        assert nxt.status_code == 200
        seen.extend(row["id"] for row in nxt.json())
        cursor = nxt.headers.get("X-Next-Cursor")

    assert len(seen) == expected_total
    assert len(set(seen)) == expected_total, "no row may repeat across pages"


def test_conversations_cursor_pages_through_all(client, iso_headers):
    _seed_conversations(client, iso_headers, 5)
    _page_through(client, iso_headers, "/v1/conversations", limit=2, expected_total=5)


def test_conversations_no_cursor_on_partial_page(client, iso_headers):
    _seed_conversations(client, iso_headers, 2)
    r = client.get("/v1/conversations?limit=50", headers=iso_headers)
    assert r.status_code == 200
    assert "X-Next-Cursor" not in r.headers


def test_tasks_cursor_pages_through_all(client, iso_headers):
    _seed_tasks(client, iso_headers, 5)
    _page_through(client, iso_headers, "/v1/tasks", limit=2, expected_total=5)


def test_tasks_no_cursor_on_partial_page(client, iso_headers):
    _seed_tasks(client, iso_headers, 2)
    r = client.get("/v1/tasks?limit=50", headers=iso_headers)
    assert r.status_code == 200
    assert "X-Next-Cursor" not in r.headers
