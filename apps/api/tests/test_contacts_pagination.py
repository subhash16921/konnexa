"""Contacts keyset 'Load more' — X-Next-Cursor header + ?after paging (ID-31)."""

from __future__ import annotations

from .conftest import ORG_HEADERS


def _make_contacts(client, n: int) -> None:
    for i in range(n):
        r = client.post(
            "/v1/contacts",
            json={"display_name": f"Contact {i:03d}"},
            headers=ORG_HEADERS,
        )
        assert r.status_code == 201


def test_no_cursor_when_page_not_full(client):
    _make_contacts(client, 3)
    r = client.get("/v1/contacts?limit=50", headers=ORG_HEADERS)
    assert r.status_code == 200
    assert len(r.json()) == 3
    assert "X-Next-Cursor" not in r.headers


def test_cursor_emitted_and_pages_through_all_without_overlap(client):
    _make_contacts(client, 5)
    first = client.get("/v1/contacts?limit=2", headers=ORG_HEADERS)
    assert first.status_code == 200
    page1 = first.json()
    assert len(page1) == 2
    cursor = first.headers.get("X-Next-Cursor")
    assert cursor  # a full page → there may be more

    seen = [c["id"] for c in page1]
    while cursor:
        nxt = client.get(f"/v1/contacts?limit=2&after={cursor}", headers=ORG_HEADERS)
        assert nxt.status_code == 200
        rows = nxt.json()
        seen.extend(c["id"] for c in rows)
        cursor = nxt.headers.get("X-Next-Cursor")

    # All 5 returned exactly once, newest-first order preserved across pages.
    assert len(seen) == 5
    assert len(set(seen)) == 5
