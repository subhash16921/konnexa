"""Dashboard "today" must be computed in the org's timezone (ID-28 hardening)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.api.routes.dashboard import org_day_bounds
from tests.conftest import ORG_HEADERS


def test_ist_evening_utc_is_next_local_day():
    # 20:00 UTC on Jul 8 is 01:30 IST on Jul 9 — "today" must be the IST Jul 9 window.
    now = datetime(2026, 7, 8, 20, 0, tzinfo=UTC)
    start, end = org_day_bounds("Asia/Kolkata", now=now)
    assert start.astimezone(UTC) == datetime(2026, 7, 8, 18, 30, tzinfo=UTC)
    assert end.astimezone(UTC) == datetime(2026, 7, 9, 18, 30, tzinfo=UTC)
    assert (start.hour, start.minute) == (0, 0)


def test_ist_morning_activity_stays_in_local_today():
    # 03:00 UTC on Jul 8 is 08:30 IST on Jul 8 — still the IST Jul 8 window,
    # whose start (Jul 7 18:30 UTC) is BEFORE UTC midnight: pre-fix this window
    # would have excluded IST early-morning activity.
    now = datetime(2026, 7, 8, 3, 0, tzinfo=UTC)
    start, _ = org_day_bounds("Asia/Kolkata", now=now)
    assert start.astimezone(UTC) == datetime(2026, 7, 7, 18, 30, tzinfo=UTC)


def test_invalid_or_missing_timezone_falls_back_to_utc():
    now = datetime(2026, 7, 8, 20, 0, tzinfo=UTC)
    for tz_name in (None, "", "Not/AZone"):
        start, end = org_day_bounds(tz_name, now=now)
        assert start == datetime(2026, 7, 8, 0, 0, tzinfo=UTC)
        assert end == datetime(2026, 7, 9, 0, 0, tzinfo=UTC)


def test_stats_endpoint_still_serves(client):
    resp = client.get("/v1/dashboard/stats", headers=ORG_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"open_conversations", "tasks_due_today", "calls_today", "messages_today"}
