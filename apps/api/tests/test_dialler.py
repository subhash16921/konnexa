"""
Tests for the Sprint 3 power dialler routes.

Covers:
  - DNC CRUD and CSV upload
  - Disposition code CRUD
  - Campaign status transitions + Redis queue loading
  - Agent session lifecycle (create / pause / resume / end)
  - Disposition submit (happy path, duplicate, unknown code, DNC trigger,
    callback task creation, retry scheduling)
  - Supervisor dashboard snapshot
"""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.core.redis import get_redis
from app.db.session import get_db
from app.main import app
from app.models.crm import Contact, ContactChannel
from app.models.dialler import CampaignCall, CampaignSession, DispositionCode
from app.models.templates import Campaign, CampaignRecipient

# ── Helpers ───────────────────────────────────────────────────────────────────

REGISTER = {
    "org_name": "Dialler Org",
    "org_slug": "dialler-org",
    "full_name": "Admin",
    "email": "admin@dialler-org.com",
    "password": "supersecret123",
}


def _csv(content: str) -> dict:
    """Build a multipart file dict for TestClient."""
    return {"file": ("upload.csv", io.BytesIO(content.encode()), "text/csv")}


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def dclient(db, fake_redis):
    """TestClient with real test DB + in-process fake Redis. No TEST_ORG pre-seeded."""

    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_redis] = lambda: fake_redis
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def auth(dclient, db):
    """Register a fresh org+admin and return (headers, org_id).

    Strips the FR-15 seeded disposition codes: these tests exercise the
    disposition CRUD/submit surfaces from a blank slate and predate seeding
    (seed behavior itself is covered in test_seeds.py).
    """
    r = dclient.post("/v1/auth/register", json=REGISTER)
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = dclient.get("/v1/auth/me", headers=headers).json()
    db.query(DispositionCode).filter_by(organization_id=me["organization_id"]).delete()
    db.commit()
    return headers, me["organization_id"]


@pytest.fixture
def draft_campaign(dclient, auth):
    headers, _ = auth
    r = dclient.post(
        "/v1/campaigns",
        json={"name": "Voice Campaign", "campaign_type": "voice"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def active_campaign(dclient, auth, draft_campaign):
    headers, _ = auth
    r = dclient.patch(
        f"/v1/campaigns/{draft_campaign['id']}/status",
        json={"status": "active"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return draft_campaign


@pytest.fixture
def disposition_setup(db, dclient, auth, fake_redis):
    """
    Builds a complete DB + Redis state for disposition submit tests:
    active campaign, contact + voice channel, campaign recipient, active session,
    open campaign call, and a default disposition code.
    """
    headers, org_id = auth
    org_uuid = uuid.UUID(org_id)

    me = dclient.get("/v1/auth/me", headers=headers).json()
    user_id = uuid.UUID(me["user_id"])

    campaign = Campaign(
        organization_id=org_uuid,
        name="Disp Test Campaign",
        campaign_type="voice",
        status="active",
        max_daily_attempts=3,
    )
    db.add(campaign)

    contact = Contact(organization_id=org_uuid, display_name="Test Contact")
    db.add(contact)
    db.flush()

    channel = ContactChannel(
        organization_id=org_uuid,
        contact_id=contact.id,
        channel_type="voice",
        channel_value="+14155550100",
        is_primary=True,
    )
    db.add(channel)

    recipient = CampaignRecipient(
        organization_id=org_uuid,
        campaign_id=campaign.id,
        contact_id=contact.id,
        status="pending",
    )
    db.add(recipient)
    db.flush()

    now = datetime.now(UTC)
    session = CampaignSession(
        organization_id=org_uuid,
        campaign_id=campaign.id,
        agent_user_id=user_id,
        status="active",
        started_at=now,
        last_active_at=now,
    )
    db.add(session)
    db.flush()

    campaign_call = CampaignCall(
        organization_id=org_uuid,
        campaign_id=campaign.id,
        session_id=session.id,
        campaign_recipient_id=recipient.id,
        attempt_number=1,
        acw_started_at=now,
    )
    db.add(campaign_call)

    disp_code = DispositionCode(
        organization_id=org_uuid,
        code="interested",
        label="Interested",
        is_default=True,
        triggers_dnc=False,
    )
    db.add(disp_code)
    db.commit()

    from app.services.dialler import ACW_KEY, AgentStatus, agent_state_set

    agent_state_set(
        fake_redis,
        user_id,
        session_id=str(session.id),
        campaign_id=str(campaign.id),
        status=AgentStatus.acw.value,
        current_campaign_call_id=str(campaign_call.id),
    )
    fake_redis.set(ACW_KEY.format(org_uuid, campaign_call.id), "1", ex=30)

    return {
        "headers": headers,
        "org_id": org_id,
        "org_uuid": org_uuid,
        "campaign": campaign,
        "session": session,
        "campaign_call": campaign_call,
        "recipient": recipient,
        "contact": contact,
        "channel": channel,
        "disp_code": disp_code,
        "user_id": user_id,
    }


# ═══════════════════════════════ DNC ═════════════════════════════════════════


class TestDNC:
    def test_list_empty(self, dclient, auth):
        headers, org_id = auth
        r = dclient.get(f"/v1/organizations/{org_id}/dnc", headers=headers)
        assert r.status_code == 200
        assert r.json() == []

    def test_add_valid_number(self, dclient, auth):
        headers, org_id = auth
        r = dclient.post(
            f"/v1/organizations/{org_id}/dnc",
            json={"phone": "+14155550100"},
            headers=headers,
        )
        assert r.status_code == 201
        data = r.json()
        assert data["phone"] == "+14155550100"
        assert data["source"] == "manual"

    def test_add_with_reason(self, dclient, auth):
        headers, org_id = auth
        r = dclient.post(
            f"/v1/organizations/{org_id}/dnc",
            json={"phone": "+14155550101", "reason": "Customer request"},
            headers=headers,
        )
        assert r.status_code == 201
        assert r.json()["reason"] == "Customer request"

    def test_add_duplicate_returns_409(self, dclient, auth):
        headers, org_id = auth
        payload = {"phone": "+14155550100"}
        dclient.post(f"/v1/organizations/{org_id}/dnc", json=payload, headers=headers)
        r = dclient.post(f"/v1/organizations/{org_id}/dnc", json=payload, headers=headers)
        assert r.status_code == 409

    def test_add_invalid_phone_returns_422(self, dclient, auth):
        headers, org_id = auth
        r = dclient.post(
            f"/v1/organizations/{org_id}/dnc",
            json={"phone": "not-a-phone"},
            headers=headers,
        )
        assert r.status_code == 422

    def test_list_returns_added_entry(self, dclient, auth):
        headers, org_id = auth
        dclient.post(
            f"/v1/organizations/{org_id}/dnc",
            json={"phone": "+14155550100"},
            headers=headers,
        )
        r = dclient.get(f"/v1/organizations/{org_id}/dnc", headers=headers)
        assert r.status_code == 200
        assert len(r.json()) == 1

    def test_remove_entry(self, dclient, auth):
        headers, org_id = auth
        dclient.post(
            f"/v1/organizations/{org_id}/dnc",
            json={"phone": "+14155550100"},
            headers=headers,
        )
        r = dclient.delete(f"/v1/organizations/{org_id}/dnc/+14155550100", headers=headers)
        assert r.status_code == 204
        assert dclient.get(f"/v1/organizations/{org_id}/dnc", headers=headers).json() == []

    def test_remove_not_found_returns_404(self, dclient, auth):
        headers, org_id = auth
        r = dclient.delete(f"/v1/organizations/{org_id}/dnc/+14155559999", headers=headers)
        assert r.status_code == 404

    def test_csv_upload_adds_entries(self, dclient, auth):
        headers, org_id = auth
        r = dclient.post(
            f"/v1/organizations/{org_id}/dnc/upload",
            files=_csv("phone\n+14155550101\n+14155550102\n"),
            headers=headers,
        )
        assert r.status_code == 200
        data = r.json()
        assert data["added"] == 2
        assert data["skipped_invalid"] == 0
        assert data["skipped_duplicate"] == 0

    def test_csv_upload_deduplicates(self, dclient, auth):
        headers, org_id = auth
        dclient.post(
            f"/v1/organizations/{org_id}/dnc",
            json={"phone": "+14155550101"},
            headers=headers,
        )
        r = dclient.post(
            f"/v1/organizations/{org_id}/dnc/upload",
            files=_csv("phone\n+14155550101\n+14155550102\n"),
            headers=headers,
        )
        data = r.json()
        assert data["added"] == 1
        assert data["skipped_duplicate"] == 1

    def test_csv_upload_skips_invalid_phones(self, dclient, auth):
        headers, org_id = auth
        r = dclient.post(
            f"/v1/organizations/{org_id}/dnc/upload",
            files=_csv("phone\nnot-a-number\n+14155550200\n"),
            headers=headers,
        )
        data = r.json()
        assert data["added"] == 1
        assert data["skipped_invalid"] == 1

    def test_wrong_org_returns_403(self, dclient, auth):
        headers, _ = auth
        r = dclient.get(f"/v1/organizations/{uuid.uuid4()}/dnc", headers=headers)
        assert r.status_code == 403


# ══════════════════════════ Disposition codes ═════════════════════════════════


class TestDispositionCodes:
    def test_list_empty(self, dclient, auth):
        headers, org_id = auth
        r = dclient.get(f"/v1/organizations/{org_id}/disposition-codes", headers=headers)
        assert r.status_code == 200
        assert r.json() == []

    def test_create_code(self, dclient, auth):
        headers, org_id = auth
        r = dclient.post(
            f"/v1/organizations/{org_id}/disposition-codes",
            json={"code": "interested", "label": "Interested", "triggers_dnc": False},
            headers=headers,
        )
        assert r.status_code == 201
        data = r.json()
        assert data["code"] == "interested"
        assert data["triggers_dnc"] is False

    def test_create_duplicate_code_returns_409(self, dclient, auth):
        headers, org_id = auth
        payload = {"code": "interested", "label": "Interested"}
        dclient.post(f"/v1/organizations/{org_id}/disposition-codes", json=payload, headers=headers)
        r = dclient.post(
            f"/v1/organizations/{org_id}/disposition-codes", json=payload, headers=headers
        )
        assert r.status_code == 409

    def test_list_returns_created_codes(self, dclient, auth):
        headers, org_id = auth
        for code, label in [("interested", "Interested"), ("no_answer", "No Answer")]:
            dclient.post(
                f"/v1/organizations/{org_id}/disposition-codes",
                json={"code": code, "label": label},
                headers=headers,
            )
        r = dclient.get(f"/v1/organizations/{org_id}/disposition-codes", headers=headers)
        assert len(r.json()) == 2

    def test_update_code(self, dclient, auth):
        headers, org_id = auth
        created = dclient.post(
            f"/v1/organizations/{org_id}/disposition-codes",
            json={"code": "callback", "label": "Callback"},
            headers=headers,
        ).json()
        r = dclient.patch(
            f"/v1/organizations/{org_id}/disposition-codes/{created['id']}",
            json={"label": "Call Back Later", "retry_after_min": 60, "max_retries": 3},
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()["label"] == "Call Back Later"
        assert r.json()["retry_after_min"] == 60

    def test_update_not_found_returns_404(self, dclient, auth):
        headers, org_id = auth
        r = dclient.patch(
            f"/v1/organizations/{org_id}/disposition-codes/{uuid.uuid4()}",
            json={"label": "Ghost"},
            headers=headers,
        )
        assert r.status_code == 404

    def test_delete_code(self, dclient, auth):
        headers, org_id = auth
        created = dclient.post(
            f"/v1/organizations/{org_id}/disposition-codes",
            json={"code": "dnc_req", "label": "DNC Request", "triggers_dnc": True},
            headers=headers,
        ).json()
        r = dclient.delete(
            f"/v1/organizations/{org_id}/disposition-codes/{created['id']}",
            headers=headers,
        )
        assert r.status_code == 204
        assert (
            dclient.get(f"/v1/organizations/{org_id}/disposition-codes", headers=headers).json()
            == []
        )


# ══════════════════════════ Campaign status ═══════════════════════════════════


class TestCampaignStatus:
    def test_draft_to_active(self, dclient, auth, draft_campaign):
        headers, _ = auth
        r = dclient.patch(
            f"/v1/campaigns/{draft_campaign['id']}/status",
            json={"status": "active"},
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()["status"] == "active"

    def test_activate_loads_redis_queue(self, dclient, auth, draft_campaign, fake_redis):
        headers, org_id = auth
        # Upload one contact so there is a recipient to queue
        dclient.post(
            f"/v1/campaigns/{draft_campaign['id']}/contacts/upload",
            files=_csv("name,phone\nTest Lead,+14155550200\n"),
            headers=headers,
        )
        r = dclient.patch(
            f"/v1/campaigns/{draft_campaign['id']}/status",
            json={"status": "active"},
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()["queue_loaded"] >= 1

    def test_active_to_paused(self, dclient, auth, active_campaign):
        headers, _ = auth
        r = dclient.patch(
            f"/v1/campaigns/{active_campaign['id']}/status",
            json={"status": "paused"},
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()["status"] == "paused"

    def test_invalid_transition_returns_409(self, dclient, auth, draft_campaign):
        headers, _ = auth
        r = dclient.patch(
            f"/v1/campaigns/{draft_campaign['id']}/status",
            json={"status": "completed"},
            headers=headers,
        )
        assert r.status_code == 409

    def test_archived_cannot_transition(self, dclient, auth, draft_campaign):
        headers, _ = auth
        cid = draft_campaign["id"]
        dclient.patch(f"/v1/campaigns/{cid}/status", json={"status": "archived"}, headers=headers)
        r = dclient.patch(f"/v1/campaigns/{cid}/status", json={"status": "active"}, headers=headers)
        assert r.status_code == 409


# ══════════════════════════ Sessions ═════════════════════════════════════════


class TestSessions:
    def test_create_session_draft_campaign_returns_409(self, dclient, auth, draft_campaign):
        headers, _ = auth
        r = dclient.post(
            "/v1/dialler/sessions",
            json={"campaign_id": draft_campaign["id"]},
            headers=headers,
        )
        assert r.status_code == 409
        assert "not active" in r.json()["detail"].lower()

    def test_create_session_outside_hours_returns_409(self, dclient, auth, active_campaign):
        headers, _ = auth
        with patch("app.api.routes.dialler.calling_hours_ok", return_value=False):
            r = dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            )
        assert r.status_code == 409
        assert "calling hours" in r.json()["detail"].lower()

    def test_create_session_happy_path(self, dclient, auth, active_campaign):
        headers, _ = auth
        with (
            patch("app.api.routes.dialler.calling_hours_ok", return_value=True),
            patch("app.api.routes.dialler.dial_next"),
        ):
            r = dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            )
        assert r.status_code == 201
        data = r.json()
        assert data["status"] == "active"
        assert data["campaign_id"] == active_campaign["id"]

    def test_duplicate_session_returns_409(self, dclient, auth, active_campaign):
        headers, _ = auth
        with (
            patch("app.api.routes.dialler.calling_hours_ok", return_value=True),
            patch("app.api.routes.dialler.dial_next"),
        ):
            dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            )
            r = dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            )
        assert r.status_code == 409
        assert "Leave your current campaign session" in r.json()["detail"]

    def test_pause_session(self, dclient, auth, active_campaign):
        headers, _ = auth
        with (
            patch("app.api.routes.dialler.calling_hours_ok", return_value=True),
            patch("app.api.routes.dialler.dial_next"),
        ):
            session = dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            ).json()
            r = dclient.patch(
                f"/v1/dialler/sessions/{session['id']}",
                json={"action": "pause"},
                headers=headers,
            )
        assert r.status_code == 200
        assert r.json()["status"] == "paused"

    def test_pause_then_resume_session(self, dclient, auth, active_campaign):
        headers, _ = auth
        with (
            patch("app.api.routes.dialler.calling_hours_ok", return_value=True),
            patch("app.api.routes.dialler.dial_next"),
        ):
            session = dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            ).json()
            dclient.patch(
                f"/v1/dialler/sessions/{session['id']}",
                json={"action": "pause"},
                headers=headers,
            )
            r = dclient.patch(
                f"/v1/dialler/sessions/{session['id']}",
                json={"action": "resume"},
                headers=headers,
            )
        assert r.status_code == 200
        assert r.json()["status"] == "active"

    def test_end_session(self, dclient, auth, active_campaign):
        headers, _ = auth
        with (
            patch("app.api.routes.dialler.calling_hours_ok", return_value=True),
            patch("app.api.routes.dialler.dial_next"),
        ):
            session = dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            ).json()
            r = dclient.patch(
                f"/v1/dialler/sessions/{session['id']}",
                json={"action": "end"},
                headers=headers,
            )
        assert r.status_code == 200
        assert r.json()["status"] == "ended"
        assert r.json()["ended_at"] is not None

    def test_end_already_ended_returns_409(self, dclient, auth, active_campaign):
        headers, _ = auth
        with (
            patch("app.api.routes.dialler.calling_hours_ok", return_value=True),
            patch("app.api.routes.dialler.dial_next"),
        ):
            session = dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            ).json()
            dclient.patch(
                f"/v1/dialler/sessions/{session['id']}",
                json={"action": "end"},
                headers=headers,
            )
            r = dclient.patch(
                f"/v1/dialler/sessions/{session['id']}",
                json={"action": "end"},
                headers=headers,
            )
        assert r.status_code == 409


# ══════════════════════════ Disposition ══════════════════════════════════════


class TestDisposition:
    def test_submit_happy_path(self, dclient, disposition_setup):
        headers = disposition_setup["headers"]
        cc_id = disposition_setup["campaign_call"].id
        with patch("app.api.routes.dialler.dial_next"):
            r = dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={"code": "interested", "note": "Very keen"},
                headers=headers,
            )
        assert r.status_code == 200
        assert r.json() == {"status": "ok", "disposition": "interested"}

    def test_submit_duplicate_returns_409(self, dclient, disposition_setup):
        headers = disposition_setup["headers"]
        cc_id = disposition_setup["campaign_call"].id
        with patch("app.api.routes.dialler.dial_next"):
            dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={"code": "interested"},
                headers=headers,
            )
            r = dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={"code": "interested"},
                headers=headers,
            )
        assert r.status_code == 409
        assert "already submitted" in r.json()["detail"].lower()

    def test_submit_unknown_code_returns_422(self, dclient, disposition_setup):
        headers = disposition_setup["headers"]
        cc_id = disposition_setup["campaign_call"].id
        with patch("app.api.routes.dialler.dial_next"):
            r = dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={"code": "no_such_code"},
                headers=headers,
            )
        assert r.status_code == 422

    def test_callback_without_date_returns_422(self, db, dclient, disposition_setup):
        org_uuid = disposition_setup["org_uuid"]
        db.add(
            DispositionCode(
                organization_id=org_uuid,
                code="callback_requested",
                label="Callback Requested",
            )
        )
        db.commit()

        headers = disposition_setup["headers"]
        cc_id = disposition_setup["campaign_call"].id
        with patch("app.api.routes.dialler.dial_next"):
            r = dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={"code": "callback_requested"},
                headers=headers,
            )
        assert r.status_code == 422
        assert "scheduled_callback_at" in r.json()["detail"].lower()

    def test_callback_creates_task(self, db, dclient, disposition_setup):
        from sqlalchemy import select

        from app.models.crm import Task

        org_uuid = disposition_setup["org_uuid"]
        db.add(
            DispositionCode(
                organization_id=org_uuid,
                code="callback_requested",
                label="Callback Requested",
            )
        )
        db.commit()

        headers = disposition_setup["headers"]
        cc_id = disposition_setup["campaign_call"].id
        with patch("app.api.routes.dialler.dial_next"):
            r = dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={
                    "code": "callback_requested",
                    "scheduled_callback_at": "2026-07-01T10:00:00Z",
                },
                headers=headers,
            )
        assert r.status_code == 200

        tasks = db.scalars(select(Task).where(Task.organization_id == org_uuid)).all()
        assert len(tasks) == 1
        assert tasks[0].title == "Call back — campaign follow-up"

    def test_triggers_dnc_adds_entry(self, db, dclient, disposition_setup):
        from sqlalchemy import select

        from app.models.dialler import DNCEntry

        org_uuid = disposition_setup["org_uuid"]
        db.add(
            DispositionCode(
                organization_id=org_uuid,
                code="dnc_request",
                label="DNC Request",
                triggers_dnc=True,
            )
        )
        db.commit()

        headers = disposition_setup["headers"]
        cc_id = disposition_setup["campaign_call"].id
        with patch("app.api.routes.dialler.dial_next"):
            r = dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={"code": "dnc_request"},
                headers=headers,
            )
        assert r.status_code == 200

        entries = db.scalars(select(DNCEntry).where(DNCEntry.organization_id == org_uuid)).all()
        assert any(e.phone == "+14155550100" for e in entries)

    def test_retry_rule_schedules_retry(self, db, dclient, disposition_setup):
        org_uuid = disposition_setup["org_uuid"]
        db.add(
            DispositionCode(
                organization_id=org_uuid,
                code="no_answer",
                label="No Answer",
                retry_after_min=60,
                max_retries=3,
            )
        )
        db.commit()

        headers = disposition_setup["headers"]
        cc_id = disposition_setup["campaign_call"].id
        with (
            patch("app.api.routes.dialler.dial_next"),
            patch("app.api.routes.dialler.schedule_dialler_retry") as mock_retry,
        ):
            r = dclient.post(
                f"/v1/dialler/calls/{cc_id}/disposition",
                json={"code": "no_answer"},
                headers=headers,
            )
        assert r.status_code == 200
        mock_retry.assert_called_once()


# ══════════════════════════ Dashboard ════════════════════════════════════════


class TestDashboard:
    def test_snapshot_empty(self, dclient, auth):
        headers, _ = auth
        r = dclient.get("/v1/dialler/dashboard", headers=headers)
        assert r.status_code == 200
        assert r.json() == []

    def test_snapshot_requires_auth(self, dclient):
        r = dclient.get("/v1/dialler/dashboard")
        assert r.status_code == 401

    def test_snapshot_shows_active_session(self, dclient, auth, active_campaign, fake_redis):
        headers, _ = auth
        with (
            patch("app.api.routes.dialler.calling_hours_ok", return_value=True),
            patch("app.api.routes.dialler.dial_next"),
        ):
            dclient.post(
                "/v1/dialler/sessions",
                json={"campaign_id": active_campaign["id"]},
                headers=headers,
            )
        r = dclient.get("/v1/dialler/dashboard", headers=headers)
        assert r.status_code == 200
        sessions = r.json()
        assert len(sessions) == 1
        assert sessions[0]["session_status"] == "active"


# ═══════════════════════ Agent state call ids (Story 2.3) ════════════════════


class TestAgentStateCallIds:
    def test_status_webhook_puts_call_id_on_agent_state(
        self, dclient, db, disposition_setup, fake_redis, monkeypatch
    ):
        """ACW polls GET /v1/calls/{id}/ai-notes by Call id (AD-4) — the dialler
        status webhook must expose it on the agent state hash."""
        from app.api.routes import webhooks as webhooks_module
        from app.services.dialler import agent_state_get

        env = disposition_setup
        monkeypatch.setattr(webhooks_module, "get_redis", lambda: fake_redis)

        call_sid = "CA" + "7" * 32
        fake_redis.hset(
            f"dialler:twilio:{call_sid}",
            mapping={
                "campaign_call_id": str(env["campaign_call"].id),
                "session_id": str(env["session"].id),
                "org_id": env["org_id"],
                "recipient_id": str(env["recipient"].id),
            },
        )

        r = dclient.post(
            "/v1/webhooks/twilio/dialler/status",
            data={"CallSid": call_sid, "CallStatus": "in-progress", "From": "+1", "To": "+2"},
        )
        assert r.status_code == 204

        state = agent_state_get(fake_redis, env["user_id"])
        assert state["status"] == "on_call"
        call_id = state["current_call_id"]
        assert call_id  # non-empty — the created Call's id

        # …and it survives the completed transition (ACW state).
        r = dclient.post(
            "/v1/webhooks/twilio/dialler/status",
            data={
                "CallSid": call_sid,
                "CallStatus": "completed",
                "CallDuration": "60",
                "From": "+1",
                "To": "+2",
            },
        )
        assert r.status_code == 204
        state = agent_state_get(fake_redis, env["user_id"])
        assert state["status"] == "acw"
        assert state["current_call_id"] == call_id

    def test_sessions_me_exposes_new_fields(self, dclient, disposition_setup, fake_redis):
        from app.services.dialler import agent_state_set

        env = disposition_setup
        agent_state_set(
            fake_redis,
            env["user_id"],
            current_call_id="11111111-1111-1111-1111-111111111111",
            current_contact_id=str(env["contact"].id),
        )
        r = dclient.get("/v1/dialler/sessions/me", headers=env["headers"])
        assert r.status_code == 200
        body = r.json()
        assert body["current_call_id"] == "11111111-1111-1111-1111-111111111111"
        assert body["current_contact_id"] == str(env["contact"].id)

    def test_completed_without_call_row_leaves_call_id_blank(
        self, dclient, db, disposition_setup, fake_redis, monkeypatch
    ):
        """busy/no-answer can complete without an in-progress event — the ACW
        state must not carry a call id that was never set for this call."""
        from app.api.routes import webhooks as webhooks_module
        from app.services.dialler import agent_state_get

        env = disposition_setup
        monkeypatch.setattr(webhooks_module, "get_redis", lambda: fake_redis)

        call_sid = "CA" + "8" * 32
        fake_redis.hset(
            f"dialler:twilio:{call_sid}",
            mapping={
                "campaign_call_id": str(env["campaign_call"].id),
                "session_id": str(env["session"].id),
                "org_id": env["org_id"],
                "recipient_id": str(env["recipient"].id),
            },
        )

        r = dclient.post(
            "/v1/webhooks/twilio/dialler/status",
            data={"CallSid": call_sid, "CallStatus": "no-answer", "From": "+1", "To": "+2"},
        )
        assert r.status_code == 204
        state = agent_state_get(fake_redis, env["user_id"])
        assert state["status"] == "acw"
        assert state.get("current_call_id", "") == ""  # never set, never invented

    def test_dial_next_blanks_previous_call_id(
        self, db, disposition_setup, fake_redis, monkeypatch
    ):
        """The hash merges fields — dial_next must blank the previous call's id
        so it can't leak into the new call's ACW (anti-leak invariant)."""
        from types import SimpleNamespace

        from app.core.config import settings
        from app.services import dialler as dialler_svc

        env = disposition_setup
        dialler_svc.agent_state_set(
            fake_redis, env["user_id"], current_call_id="stale-previous-call"
        )
        fake_redis.rpush(dialler_svc.QUEUE_KEY.format(env["campaign"].id), str(env["recipient"].id))
        monkeypatch.setattr(settings, "twilio_from_number", "+15550001111")

        with (
            patch("app.services.dialler.calling_hours_ok", return_value=True),
            patch(
                "app.services.dialler.twilio_svc.initiate_dialler_call",
                return_value=SimpleNamespace(twilio_call_sid="CA" + "6" * 32, status="queued"),
            ),
        ):
            result = dialler_svc.dial_next(db, fake_redis, env["session"])

        assert result.action == "dialling"
        state = dialler_svc.agent_state_get(fake_redis, env["user_id"])
        assert state["current_call_id"] == ""
        assert state["current_contact_id"] == str(env["contact"].id)
