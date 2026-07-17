"""Fail-closed enforcement at the action boundaries (Story 1.2).

Denial paths use a bare org (no grants). Allowed paths for the same endpoints
are covered by the whole existing suite: the conftest org is fully granted and
the dialler/voice tests run on self-serve trial orgs (voice:outbound).
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.crm import Contact
from app.models.entitlements import OrgEntitlement
from app.models.identity import Membership, Organization, User
from app.models.messaging import Conversation
from app.models.templates import Campaign
from app.services.entitlements import invalidate_entitlements


@pytest.fixture
def bare_org(db, org):
    """An org with NO entitlements (org fixture keeps the app-level TEST org alive)."""
    o = Organization(name="Bare Org", slug="bare-org")
    db.add(o)
    db.commit()
    return o


@pytest.fixture
def bare_auth(db, bare_org):
    """Owner user + JWT for the bare org (endpoints that need get_current_user)."""
    user = User(
        email="owner@bare.example", full_name="Bare Owner", password_hash=hash_password("x" * 10)
    )
    db.add(user)
    db.flush()
    db.add(
        Membership(organization_id=bare_org.id, user_id=user.id, role="owner", billing_access=True)
    )
    db.commit()
    token = create_access_token(user_id=str(user.id), org_id=str(bare_org.id), role="owner")
    return {"Authorization": f"Bearer {token}"}


def _hdr(o):
    return {"X-Organization-Id": str(o.id)}


def _assert_denied(resp, service):
    assert resp.status_code == 403, resp.text
    body = resp.json()
    assert body["detail"] == f"entitlement_missing: {service}"
    assert body["status"] == 403


# ── Boundary 1: outbound message create ─────────────────────────────────────


def test_outbound_message_denied_without_channel_service(client, db, bare_org, bare_auth):
    contact = Contact(organization_id=bare_org.id, display_name="C")
    db.add(contact)
    db.flush()
    convo = Conversation(organization_id=bare_org.id, contact_id=contact.id, channel_type="sms")
    db.add(convo)
    db.commit()

    resp = client.post(
        "/v1/conversations/messages",
        json={"conversation_id": str(convo.id), "direction": "outbound", "body": "hi"},
        headers=bare_auth,
    )
    _assert_denied(resp, "sms:outbound")
    # nothing persisted as a message
    from app.models.messaging import Message

    assert db.scalars(select(Message).where(Message.organization_id == bare_org.id)).all() == []


def test_inbound_message_rejected_at_api(client, db, bare_org, bare_auth):
    # Inbound is webhook-only now (forgery fix) — the API 422s before
    # entitlements are even consulted.
    contact = Contact(organization_id=bare_org.id, display_name="C")
    db.add(contact)
    db.flush()
    convo = Conversation(organization_id=bare_org.id, contact_id=contact.id, channel_type="sms")
    db.add(convo)
    db.commit()

    resp = client.post(
        "/v1/conversations/messages",
        json={"conversation_id": str(convo.id), "direction": "inbound", "body": "hello"},
        headers=bare_auth,
    )
    assert resp.status_code == 422, resp.text


# ── Boundary 2: outbound call create ────────────────────────────────────────


def test_outbound_call_denied_without_voice_out(client, bare_org):
    resp = client.post(
        "/v1/calls",
        json={"direction": "outbound", "call_type": "pstn", "to_number": "+911234567890"},
        headers=_hdr(bare_org),
    )
    _assert_denied(resp, "voice:outbound")


def test_softphone_call_denied_without_voice_out(client, bare_org, bare_auth):
    resp = client.post("/v1/voice/calls", json={"to_number": "+911234567890"}, headers=bare_auth)
    _assert_denied(resp, "voice:outbound")


# ── Boundary 3: voice token mint (any voice service qualifies) ──────────────


def test_voice_token_denied_without_any_voice_service(client, bare_org, bare_auth):
    resp = client.get("/v1/voice/token", headers=bare_auth)
    assert resp.status_code == 403
    assert "entitlement_missing" in resp.json()["detail"]


def test_voice_token_allowed_with_only_inbound(client, db, bare_org, bare_auth):
    db.add(OrgEntitlement(organization_id=bare_org.id, service="voice:inbound", granted=True))
    db.commit()
    invalidate_entitlements(bare_org.id)
    resp = client.get("/v1/voice/token", headers=bare_auth)
    assert resp.status_code != 403  # 503 acceptable here (no Twilio config in tests)


# ── Boundary 4: campaign activation ─────────────────────────────────────────


def test_campaign_activation_denied_without_channel_service(client, db, bare_org, bare_auth):
    campaign = Campaign(
        organization_id=bare_org.id, name="Blast", campaign_type="sms", status="draft"
    )
    db.add(campaign)
    db.commit()

    resp = client.patch(
        f"/v1/campaigns/{campaign.id}/status", json={"status": "active"}, headers=bare_auth
    )
    _assert_denied(resp, "sms:outbound")
    db.refresh(campaign)
    assert campaign.status == "draft"  # transition blocked

    # pause-direction transitions stay unaffected: archive needs no entitlement
    resp = client.patch(
        f"/v1/campaigns/{campaign.id}/status", json={"status": "archived"}, headers=bare_auth
    )
    assert resp.status_code == 200, resp.text


# ── Boundary 5: dialler session start ───────────────────────────────────────


def test_dialler_session_denied_without_voice_out(client, bare_org, bare_auth):
    resp = client.post(
        "/v1/dialler/sessions", json={"campaign_id": str(uuid.uuid4())}, headers=bare_auth
    )
    _assert_denied(resp, "voice:outbound")


# ── Toggle takes effect without restart (AC-5) ──────────────────────────────


def test_grant_toggle_takes_effect_on_next_request(client, db, bare_org):
    payload = {"direction": "outbound", "call_type": "pstn", "to_number": "+911234567890"}
    assert client.post("/v1/calls", json=payload, headers=_hdr(bare_org)).status_code == 403

    db.add(OrgEntitlement(organization_id=bare_org.id, service="voice:outbound", granted=True))
    db.commit()
    invalidate_entitlements(bare_org.id)

    assert client.post("/v1/calls", json=payload, headers=_hdr(bare_org)).status_code == 201

    row = db.scalar(
        select(OrgEntitlement).where(
            OrgEntitlement.organization_id == bare_org.id,
            OrgEntitlement.service == "voice:outbound",
        )
    )
    row.granted = False
    db.commit()
    invalidate_entitlements(bare_org.id)

    assert client.post("/v1/calls", json=payload, headers=_hdr(bare_org)).status_code == 403


# ── Review fixes: real send/dial paths, not just bookkeeping ─────────────────


def test_voice_token_outbound_grant_gated(client, db, bare_org, bare_auth):
    """Inbound-only org gets a token but WITHOUT the outbound-dial grant."""
    import base64
    import json as _json
    from unittest.mock import patch

    db.add(OrgEntitlement(organization_id=bare_org.id, service="voice:inbound", granted=True))
    db.commit()
    invalidate_entitlements(bare_org.id)

    with (
        patch("app.api.routes.voice.settings.twilio_account_sid", "AC0"),
        patch("app.api.routes.voice.settings.twilio_api_key_sid", "SK0"),
        patch("app.api.routes.voice.settings.twilio_api_key_secret", "secret"),
        patch("app.api.routes.voice.settings.twilio_twiml_app_sid", "AP0"),
    ):
        resp = client.get("/v1/voice/token", headers=bare_auth)
    assert resp.status_code == 200, resp.text
    jwt_body = resp.json()["token"].split(".")[1]
    claims = _json.loads(base64.urlsafe_b64decode(jwt_body + "=="))
    voice_grant = claims["grants"]["voice"]
    # incoming allowed, but no outgoing application → SDK cannot dial out
    assert voice_grant.get("outgoing", {}).get("application_sid") in (None, "")


def test_twiml_direct_dial_refused_without_voice_out(client, bare_org):
    """The actual dial path refuses even if a token was somehow obtained."""
    resp = client.post(
        "/v1/voice/twiml",
        data={"To": "+911234567890", "OrgId": str(bare_org.id)},
    )
    assert resp.status_code == 200  # TwiML always 200
    assert "not enabled" in resp.text.lower()
    assert "<Dial>" not in resp.text


def test_outbound_message_to_missing_conversation_is_404(client, bare_org, bare_auth):
    resp = client.post(
        "/v1/conversations/messages",
        json={"conversation_id": str(uuid.uuid4()), "direction": "outbound", "body": "x"},
        headers=bare_auth,
    )
    assert resp.status_code == 404, resp.text


def test_invalid_direction_is_422_not_500(client, org):
    resp = client.post(
        "/v1/calls",
        json={"direction": "Outbound", "call_type": "pstn", "to_number": "+911234567890"},
        headers=_hdr(org),
    )
    assert resp.status_code == 422, resp.text


def test_dial_next_stops_when_entitlement_revoked(db, org):
    """The single dialler choke point: revoked outbound entitlement pauses the session."""
    import fakeredis

    from app.models.dialler import CampaignSession
    from app.models.entitlements import OrgEntitlement
    from app.models.templates import Campaign
    from app.services.dialler import dial_next

    # org fixture is fully granted; revoke voice:outbound for this test
    row = db.scalar(
        select(OrgEntitlement).where(
            OrgEntitlement.organization_id == org.id,
            OrgEntitlement.service == "voice:outbound",
        )
    )
    row.granted = False
    agent = User(
        email="agent@dial.example", full_name="Agent", password_hash=hash_password("x" * 10)
    )
    campaign = Campaign(organization_id=org.id, name="C", campaign_type="voice", status="active")
    db.add_all([agent, campaign])
    db.flush()
    from datetime import UTC, datetime

    session = CampaignSession(
        organization_id=org.id,
        campaign_id=campaign.id,
        agent_user_id=agent.id,
        status="active",
        started_at=datetime.now(UTC),
        last_active_at=datetime.now(UTC),
    )
    db.add(session)
    db.commit()
    invalidate_entitlements(org.id)

    result = dial_next(db, fakeredis.FakeRedis(decode_responses=True), session)
    assert result.action == "entitlement_missing"
