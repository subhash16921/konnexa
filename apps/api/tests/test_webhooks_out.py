"""Outbound webhooks: endpoint management, HMAC signing, event delivery +
filtering, and event emission from the public API."""

from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.models.identity import Membership, User
from app.models.ops import AuditLog, WebhookEndpoint
from app.services import webhooks_out as svc

from .conftest import ORG_HEADERS


def _role(db, org, role, name):
    u = User(
        email=f"{name}@{org.slug}.example", full_name=name, password_hash=hash_password("x" * 10)
    )
    db.add(u)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=u.id, role=role, status="active"))
    db.commit()
    token = create_access_token(user_id=str(u.id), org_id=str(org.id), role=role)
    return u, {"Authorization": f"Bearer {token}"}


# ── Management ───────────────────────────────────────────────────────────────


def test_endpoint_lifecycle_secret_once_and_audited(client, db, org):
    created = client.post(
        "/v1/webhook-endpoints",
        json={"url": "https://example.com/hook", "events": ["contact.created", "call.completed"]},
        headers=ORG_HEADERS,
    )
    assert created.status_code == 201
    body = created.json()
    assert body["secret"].startswith("whsec_")
    assert set(body["events"]) == {"contact.created", "call.completed"}

    listed = client.get("/v1/webhook-endpoints", headers=ORG_HEADERS).json()
    assert len(listed) == 1 and listed[0]["secret"] is None
    assert db.scalar(select(AuditLog).where(AuditLog.action == "webhook.created")) is not None

    eid = body["id"]
    assert client.delete(f"/v1/webhook-endpoints/{eid}", headers=ORG_HEADERS).status_code == 204
    assert client.get("/v1/webhook-endpoints", headers=ORG_HEADERS).json() == []
    assert db.scalar(select(AuditLog).where(AuditLog.action == "webhook.deleted")) is not None


def test_https_and_valid_event_required(client, org):
    assert (
        client.post(
            "/v1/webhook-endpoints",
            json={"url": "http://insecure.com", "events": ["contact.created"]},
            headers=ORG_HEADERS,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/webhook-endpoints",
            json={"url": "https://ok.com", "events": ["bogus.event"]},
            headers=ORG_HEADERS,
        ).status_code
        == 422
    )


def test_management_is_owner_admin_only(client, db, org):
    _u, agent = _role(db, org, "agent", "agent-wh")
    assert client.get("/v1/webhook-endpoints", headers=agent).status_code == 403


# ── Signing + delivery ───────────────────────────────────────────────────────


def test_signature_is_valid_hmac():
    sig = svc.sign("s3cr3t", b"payload")
    expected = "sha256=" + hmac.new(b"s3cr3t", b"payload", hashlib.sha256).hexdigest()
    assert sig == expected


def test_emit_delivers_only_to_subscribers(client, db, org, monkeypatch):
    # Two endpoints: one subscribed to contact.created, one not.
    client.post(
        "/v1/webhook-endpoints",
        json={"url": "https://sub.example/hook", "events": ["contact.created"]},
        headers=ORG_HEADERS,
    )
    client.post(
        "/v1/webhook-endpoints",
        json={"url": "https://other.example/hook", "events": ["call.completed"]},
        headers=ORG_HEADERS,
    )

    calls: list[tuple[str, bytes, dict]] = []

    class _Resp:
        status_code = 200

    def fake_post(url, content=None, headers=None, timeout=None):
        calls.append((url, content, headers))
        return _Resp()

    monkeypatch.setattr(httpx, "post", fake_post)

    svc.emit(org.id, "contact.created", {"id": "123", "display_name": "New Lead"})

    # Only the contact.created subscriber was called, and it was signed.
    assert len(calls) == 1
    url, content, headers = calls[0]
    assert url == "https://sub.example/hook"
    assert headers["X-Konnexa-Event"] == "contact.created"
    assert headers["X-Konnexa-Signature"].startswith("sha256=")
    payload = json.loads(content)
    assert payload["event"] == "contact.created" and payload["data"]["display_name"] == "New Lead"


def test_failure_is_recorded(client, db, org, monkeypatch):
    created = client.post(
        "/v1/webhook-endpoints",
        json={"url": "https://dead.example/hook", "events": ["contact.created"]},
        headers=ORG_HEADERS,
    ).json()

    def boom(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", boom)
    svc.emit(org.id, "contact.created", {"id": "1"})

    db.expire_all()
    e = db.get(WebhookEndpoint, created["id"])
    assert e.failure_count == 1 and "refused" in (e.last_error or "")


def test_public_contact_create_emits_event(client, db, org, monkeypatch):
    # End-to-end: creating a contact via the public API fires contact.created.
    client.post(
        "/v1/webhook-endpoints",
        json={"url": "https://sub.example/hook", "events": ["contact.created"]},
        headers=ORG_HEADERS,
    )
    key = client.post(
        "/v1/api-keys", json={"name": "k", "scopes": ["contacts:write"]}, headers=ORG_HEADERS
    ).json()["secret"]

    delivered: list[str] = []

    class _Resp:
        status_code = 200

    monkeypatch.setattr(httpx, "post", lambda url, **k: (delivered.append(url), _Resp())[1])

    # TestClient runs BackgroundTasks synchronously after the response.
    r = client.post(
        "/v1/public/contacts", json={"display_name": "Webhook Lead"}, headers={"X-API-Key": key}
    )
    assert r.status_code == 201
    assert delivered == ["https://sub.example/hook"]


@pytest.fixture(autouse=True)
def _no_real_http(monkeypatch):
    """Safety net: never let a test hit the network if it forgot to stub."""

    def guard(*a, **k):
        raise AssertionError("unstubbed httpx.post in webhook test")

    monkeypatch.setattr(httpx, "post", guard)
