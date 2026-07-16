"""Voice routes — Twilio token, availability, TwiML webhooks, call records, ACW."""

from __future__ import annotations

import uuid

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.redis import get_redis
from app.db.session import get_db
from app.main import app
from app.models.calls import Call

REGISTER = {
    "org_name": "Voice Org",
    "org_slug": "voice-org",
    "full_name": "Agent One",
    "email": "agent@voice-org.com",
    "password": "supersecret123",
}


@pytest.fixture
def fake_redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def vclient(db, fake_redis):
    """TestClient with real test DB + fake Redis (voice endpoints publish call events)."""

    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_redis] = lambda: fake_redis
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def auth(vclient):
    """Register a fresh org+owner and return (headers, org_id, user_id)."""
    r = vclient.post("/v1/auth/register", json=REGISTER)
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = vclient.get("/v1/auth/me", headers=headers).json()
    return headers, me["organization_id"], me["user_id"]


# ── /voice/token ───────────────────────────────────────────────────────────────


def test_token_503_when_twilio_not_configured(vclient, auth, monkeypatch):
    headers, _, _ = auth
    for field in (
        "twilio_account_sid",
        "twilio_api_key_sid",
        "twilio_api_key_secret",
        "twilio_twiml_app_sid",
    ):
        monkeypatch.setattr(settings, field, None)
    r = vclient.get("/v1/voice/token", headers=headers)
    assert r.status_code == 503
    assert "Missing Twilio config" in r.json()["detail"]


def test_token_success_and_identity(vclient, auth, monkeypatch):
    headers, org_id, user_id = auth
    monkeypatch.setattr(settings, "twilio_account_sid", "AC" + "0" * 32)
    monkeypatch.setattr(settings, "twilio_api_key_sid", "SK" + "0" * 32)
    monkeypatch.setattr(settings, "twilio_api_key_secret", "secret")
    monkeypatch.setattr(settings, "twilio_twiml_app_sid", "AP" + "0" * 32)
    r = vclient.get("/v1/voice/token", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert data["identity"] == user_id
    assert data["organization_id"] == org_id
    assert data["token"].count(".") == 2  # JWT shape


def test_token_requires_auth(vclient):
    assert vclient.get("/v1/voice/token").status_code == 401


# ── /voice/availability ────────────────────────────────────────────────────────


def test_availability_defaults_offline(vclient, auth):
    headers, _, _ = auth
    r = vclient.get("/v1/voice/availability", headers=headers)
    assert r.status_code == 200
    assert r.json() == {"availability_status": "offline", "availability_reason": None}


def test_set_availability_break_keeps_reason_available_clears_it(vclient, auth):
    headers, _, _ = auth
    r = vclient.patch(
        "/v1/voice/availability", json={"status": "break", "reason": "lunch"}, headers=headers
    )
    assert r.status_code == 200
    assert r.json() == {"availability_status": "break", "availability_reason": "lunch"}

    r = vclient.patch("/v1/voice/availability", json={"status": "available"}, headers=headers)
    assert r.json() == {"availability_status": "available", "availability_reason": None}


def test_set_availability_rejects_unknown_status(vclient, auth):
    headers, _, _ = auth
    r = vclient.patch("/v1/voice/availability", json={"status": "vacation"}, headers=headers)
    assert r.status_code == 400


# ── /voice/twiml (outbound browser calls) ─────────────────────────────────────


def test_twiml_dials_number_with_org_action_url(vclient, org):
    r = vclient.post(
        "/v1/voice/twiml",
        data={"To": "+15551234567", "OrgId": str(org.id)},
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/xml")
    body = r.text
    assert "<Dial" in body and "+15551234567" in body
    assert f"/v1/voice/calls/status?org_id={org.id}" in body


def test_twiml_dialler_path_joins_conference(vclient, org):
    r = vclient.post("/v1/voice/twiml", data={"campaign_call_id": "abc-123"})
    assert r.status_code == 200
    assert "<Conference" in r.text
    assert "dialler-abc-123" in r.text


def test_twiml_without_destination_says_error(vclient, org):
    r = vclient.post("/v1/voice/twiml", data={})
    assert r.status_code == 200
    assert "No destination number provided" in r.text


# ── outbound call record + <Dial> action callback ─────────────────────────────


def test_create_outbound_call_and_status_callback(vclient, auth, db):
    headers, org_id, _ = auth
    sid = "CA" + "1" * 32
    r = vclient.post(
        "/v1/voice/calls",
        json={"to_number": "+15550001111", "twilio_call_sid": sid},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "initiated"

    # Twilio's <Dial> action callback finalizes the call
    r = vclient.post(
        f"/v1/voice/calls/status?org_id={org_id}",
        data={"CallSid": sid, "DialCallStatus": "completed", "DialCallDuration": "42"},
    )
    assert r.status_code == 200

    call = db.scalar(select(Call).where(Call.twilio_call_sid == sid))
    assert call is not None
    assert call.status == "completed"
    assert call.duration_seconds == 42
    assert call.ended_at is not None


def test_status_callback_without_org_is_noop(vclient, auth, db):
    headers, _, _ = auth
    sid = "CA" + "2" * 32
    vclient.post(
        "/v1/voice/calls",
        json={"to_number": "+15550001111", "twilio_call_sid": sid},
        headers=headers,
    )
    r = vclient.post("/v1/voice/calls/status", data={"CallSid": sid, "DialCallStatus": "failed"})
    assert r.status_code == 200
    call = db.scalar(select(Call).where(Call.twilio_call_sid == sid))
    assert call.status == "initiated"  # untouched without org context


# ── inbound TwiML routing ─────────────────────────────────────────────────────


def test_inbound_no_available_agent_plays_message(vclient, org):
    r = vclient.post(
        "/v1/voice/twiml/inbound",
        data={"To": "+15559998888", "From": "+15551112222", "CallSid": "CA" + "3" * 32},
    )
    assert r.status_code == 200
    assert "All agents are currently unavailable" in r.text
    assert "<Hangup" in r.text


def test_inbound_routes_to_available_agent_and_creates_call(vclient, auth, db):
    headers, org_id, user_id = auth
    vclient.patch("/v1/voice/availability", json={"status": "available"}, headers=headers)

    sid = "CA" + "4" * 32
    r = vclient.post(
        "/v1/voice/twiml/inbound",
        data={"To": "+15559998888", "From": "+15551112222", "CallSid": sid},
    )
    assert r.status_code == 200
    assert f"<Client>{user_id}</Client>" in r.text
    assert f"/v1/voice/twiml/inbound/complete?org_id={org_id}" in r.text

    call = db.scalar(select(Call).where(Call.twilio_call_sid == sid))
    assert call is not None
    assert call.direction == "inbound"
    assert call.status == "ringing"

    # Dial-leg completion callback flips the record to its final state
    r = vclient.post(
        f"/v1/voice/twiml/inbound/complete?org_id={org_id}",
        data={"CallSid": sid, "DialCallStatus": "completed", "DialCallDuration": "7"},
    )
    assert r.status_code == 200
    db.expire_all()
    call = db.scalar(select(Call).where(Call.twilio_call_sid == sid))
    assert call.status == "completed"
    assert call.duration_seconds == 7


# ── After-Call Work (disposition) ─────────────────────────────────────────────


def test_set_disposition_and_notes(vclient, auth, db):
    headers, _, _ = auth
    created = vclient.post(
        "/v1/voice/calls", json={"to_number": "+15550001111"}, headers=headers
    ).json()

    r = vclient.post(
        f"/v1/voice/calls/{created['id']}/disposition",
        json={"disposition": "resolved", "notes": "left voicemail"},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["disposition"] == "resolved"

    call = db.get(Call, uuid.UUID(created["id"]))
    assert call.payload["acw_notes"] == "left voicemail"


def test_disposition_404_for_unknown_call(vclient, auth):
    headers, _, _ = auth
    r = vclient.post(
        f"/v1/voice/calls/{uuid.uuid4()}/disposition",
        json={"disposition": "resolved"},
        headers=headers,
    )
    assert r.status_code == 404


def test_twiml_outbound_records_when_webhooks_validated(vclient, org, monkeypatch):
    # The plain softphone path must record (the dialler always did) — without
    # it no outbound softphone call can ever produce an AI note (found live
    # by Customer Zero: 8-minute call, no recording, no note).
    from app.core.config import settings

    monkeypatch.setattr(settings, "twilio_validate_webhooks", True)
    monkeypatch.setattr(settings, "twilio_auth_token", "test-token")
    from app.api import webhook_security

    monkeypatch.setattr(webhook_security, "validate_twilio_signature", lambda *a, **k: True)
    from app.api.routes import voice as voice_routes

    monkeypatch.setattr(voice_routes, "validate_twilio_signature", lambda *a, **k: True)

    r = vclient.post("/v1/voice/twiml", data={"To": "+15551234567", "OrgId": str(org.id)})
    assert r.status_code == 200
    body = r.text
    assert 'record="record-from-answer"' in body
    assert f"/v1/webhooks/twilio/recording-status?org_id={org.id}" in body


def test_twiml_outbound_no_recording_in_unsigned_dev(vclient, org):
    # Local/dev (signature validation off) must not record calls.
    r = vclient.post("/v1/voice/twiml", data={"To": "+15551234567", "OrgId": str(org.id)})
    assert r.status_code == 200
    assert "record=" not in r.text


def test_inbound_sticky_routing_prefers_last_agent(vclient, auth, db):
    # Preferred/last-agent routing: a returning caller reaches the SAME agent
    # they spoke with when that agent is available; otherwise the call falls
    # back to any available agent.
    import uuid as _uuid
    from datetime import UTC, datetime

    from app.models.identity import Membership as M
    from app.models.identity import User as U
    from app.models.messaging import ChannelAccount

    headers, org_id, first_agent_id = auth
    vclient.patch("/v1/voice/availability", json={"status": "available"}, headers=headers)

    sticky_agent = U(email=f"sticky-{_uuid.uuid4().hex[:6]}@x.com", full_name="Sticky Agent")
    db.add(sticky_agent)
    db.flush()
    sticky_membership = M(
        organization_id=org_id,
        user_id=sticky_agent.id,
        role="agent",
        status="active",
        availability_status="available",
    )
    db.add(sticky_membership)
    db.add(
        ChannelAccount(
            organization_id=org_id,
            channel_type="voice",
            provider="twilio",
            provider_account_id="+15559998888",
            status="active",
        )
    )
    caller = "+919812345678"
    db.add(
        Call(
            organization_id=org_id,
            direction="inbound",
            call_type="pstn",
            status="completed",
            from_number=caller,
            to_number="+15559998888",
            agent_user_id=sticky_agent.id,
            started_at=datetime.now(UTC),
        )
    )
    db.commit()

    sid = "CA" + "5" * 32
    r = vclient.post(
        "/v1/voice/twiml/inbound",
        data={"To": "+15559998888", "From": caller, "CallSid": sid},
    )
    assert r.status_code == 200
    assert f"<Client>{sticky_agent.id}</Client>" in r.text

    # The routed call records the agent — so the NEXT call sticks too.
    routed = db.scalar(select(Call).where(Call.twilio_call_sid == sid))
    assert routed.agent_user_id == sticky_agent.id

    # Sticky agent goes on break → falls back to the other available agent.
    sticky_membership.availability_status = "break"
    db.commit()
    r = vclient.post(
        "/v1/voice/twiml/inbound",
        data={"To": "+15559998888", "From": caller, "CallSid": "CA" + "6" * 32},
    )
    assert f"<Client>{first_agent_id}</Client>" in r.text


def test_call_log_is_agent_scoped(client, db, org):
    # Agents see THEIR calls only (Aircall/Talkdesk default); the org-wide
    # log belongs to supervisors/admins/owners.
    from datetime import UTC, datetime

    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership as M
    from app.models.identity import User as U

    def role_user(role, name):
        u = U(
            email=f"{name}@{org.slug}.example",
            full_name=name,
            password_hash=hash_password("x" * 10),
        )
        db.add(u)
        db.flush()
        db.add(M(organization_id=org.id, user_id=u.id, role=role))
        db.commit()
        token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
        return u, {"Authorization": f"Bearer {token}"}

    agent_a, headers_a = role_user("agent", "agent-a")
    _owner, headers_owner = role_user("owner", "owner-x")

    for who, num in ((agent_a.id, "+911110001111"), (None, "+912220002222")):
        db.add(
            Call(
                organization_id=org.id,
                direction="outbound",
                call_type="webrtc",
                status="completed",
                to_number=num,
                agent_user_id=who,
                started_at=datetime.now(UTC),
            )
        )
    db.commit()

    # Own + unattributed: the NULL-agent row stays visible so nobody loses
    # pre-attribution history (see services/call_visibility.py).
    agent_rows = client.get("/v1/calls", headers=headers_a).json()
    assert {r["to_number"] for r in agent_rows} == {"+911110001111", "+912220002222"}

    owner_rows = client.get("/v1/calls", headers=headers_owner).json()
    assert {r["to_number"] for r in owner_rows} == {"+911110001111", "+912220002222"}


def test_outbound_call_record_carries_agent(vclient, auth, db):
    headers, _org_id, user_id = auth
    sid = "CA" + "7" * 32
    resp = vclient.post(
        "/v1/voice/calls",
        json={"to_number": "+919999911111", "twilio_call_sid": sid},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    call = db.scalar(select(Call).where(Call.twilio_call_sid == sid))
    assert str(call.agent_user_id) == str(user_id)


@pytest.fixture()
def visibility_org(client, db, org):
    """Two agents + supervisor + viewer, one attributed call each agent,
    one unattributed legacy call. Returns (users, headers, calls) by key."""
    from datetime import UTC, datetime

    from app.core.security import create_access_token, hash_password
    from app.models.identity import Membership as M
    from app.models.identity import User as U

    users, headers = {}, {}
    for key, role in (
        ("agent_a", "agent"),
        ("agent_b", "agent"),
        ("supervisor", "supervisor"),
        ("viewer", "viewer"),
    ):
        u = U(
            email=f"{key}@{org.slug}.example",
            full_name=key,
            password_hash=hash_password("x" * 10),
        )
        db.add(u)
        db.flush()
        db.add(M(organization_id=org.id, user_id=u.id, role=role))
        users[key] = u
        token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
        headers[key] = {"Authorization": f"Bearer {token}"}
    calls = {}
    for key, agent in (("a", users["agent_a"].id), ("b", users["agent_b"].id), ("legacy", None)):
        c = Call(
            organization_id=org.id,
            direction="outbound",
            call_type="webrtc",
            status="completed",
            to_number=f"+91888000{len(calls)}111",
            agent_user_id=agent,
            recording_url=(
                f"https://api.twilio.com/2010-04-01/Accounts/AC{'0' * 32}"
                f"/Recordings/RE{str(len(calls)) * 32}"
            ),
            started_at=datetime.now(UTC),
        )
        db.add(c)
        calls[key] = c
    db.commit()
    return users, headers, calls


def test_call_visibility_matrix(client, visibility_org):
    # Agents/viewers: own + unattributed (nobody loses pre-attribution history);
    # supervisor and above: the org-wide log.
    _users, headers, calls = visibility_org

    def visible(who):
        return {r["to_number"] for r in client.get("/v1/calls", headers=headers[who]).json()}

    assert visible("agent_a") == {calls["a"].to_number, calls["legacy"].to_number}
    assert visible("viewer") == {calls["legacy"].to_number}
    assert visible("supervisor") == {c.to_number for c in calls.values()}


def test_agent_blocked_from_colleagues_call_objects(client, db, visibility_org):
    # Direct-object access must enforce the same rule as the list: recording
    # stream, AI notes, disposition, and status PATCH all 404 for a call the
    # agent does not own.
    from app.models.ai import CallAINote

    _users, headers, calls = visibility_org
    foreign = calls["b"]
    db.add(
        CallAINote(
            call_id=foreign.id,
            organization_id=foreign.organization_id,
            status="completed",
            summary="secret",
        )
    )
    db.commit()
    a = headers["agent_a"]

    assert client.get(f"/v1/calls/{foreign.id}/recording", headers=a).status_code == 404
    assert client.get(f"/v1/calls/{foreign.id}/ai-notes", headers=a).status_code == 404
    assert (
        client.post(
            f"/v1/voice/calls/{foreign.id}/disposition", json={"disposition": "spam"}, headers=a
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/v1/calls/{foreign.id}/status", json={"status": "failed"}, headers=a
        ).status_code
        == 404
    )
    # ...while the owning agent can wrap up their own call.
    assert (
        client.post(
            f"/v1/voice/calls/{calls['a'].id}/disposition",
            json={"disposition": "interested"},
            headers=headers["agent_a"],
        ).status_code
        == 200
    )


def test_contact_timeline_redacts_foreign_recordings_for_agents(client, db, org, visibility_org):
    # The merged timeline stays visible (core CRM), but recording/notes of a
    # colleague's call are redacted for agent-role viewers.
    from app.models.crm import Contact, ContactChannel

    _users, headers, calls = visibility_org
    foreign = calls["b"]
    contact = Contact(organization_id=org.id, display_name="Timeline", lifecycle_stage="lead")
    db.add(contact)
    db.flush()
    db.add(
        ContactChannel(
            organization_id=org.id,
            contact_id=contact.id,
            channel_type="voice",
            channel_value=foreign.to_number,
            is_primary=True,
        )
    )
    foreign.payload = {"acw_notes": "colleague's private wrap-up"}
    db.commit()

    rows = client.get(f"/v1/contacts/{contact.id}/calls", headers=headers["agent_a"]).json()
    row = next(r for r in rows if r["id"] == str(foreign.id))
    assert row["recording_url"] is None and row["notes"] is None

    sup_rows = client.get(f"/v1/contacts/{contact.id}/calls", headers=headers["supervisor"]).json()
    sup_row = next(r for r in sup_rows if r["id"] == str(foreign.id))
    assert sup_row["recording_url"] is not None
    assert sup_row["notes"] == "colleague's private wrap-up"


def test_global_search_scopes_calls_for_agents(client, visibility_org):
    _users, headers, calls = visibility_org
    q = calls["b"].to_number[1:8]  # number fragment matching agent B's call

    hit_ids = {
        c["id"] for c in client.get(f"/v1/search?q={q}", headers=headers["agent_a"]).json()["calls"]
    }
    assert str(calls["b"].id) not in hit_ids

    sup_ids = {
        c["id"]
        for c in client.get(f"/v1/search?q={q}", headers=headers["supervisor"]).json()["calls"]
    }
    assert str(calls["b"].id) in sup_ids
