from __future__ import annotations


WHATSAPP_PAYLOAD = {
    "id": "wamid.abc123",
    "type": "message",
    "from": "919876543210",
    "message": {"text": {"body": "Hello"}},
}


def test_webhook_accepted(client):
    r = client.post("/v1/webhooks/whatsapp", json=WHATSAPP_PAYLOAD)
    assert r.status_code == 202
    data = r.json()
    assert "id" in data
    assert data.get("status") == "received"


def test_webhook_stores_raw_payload(client, db):
    from app.models.ops import WebhookEvent

    client.post("/v1/webhooks/whatsapp", json=WHATSAPP_PAYLOAD)
    events = db.query(WebhookEvent).all()
    assert len(events) == 1
    assert events[0].provider == "whatsapp"
    assert events[0].event_type == "message"
    assert events[0].raw_payload["id"] == "wamid.abc123"


def test_webhook_different_providers(client, db):
    from app.models.ops import WebhookEvent

    client.post("/v1/webhooks/whatsapp", json={"id": "wa-1", "type": "status"})
    client.post("/v1/webhooks/pms", json={"event_id": "pms-1", "event": "appointment.created"})

    events = db.query(WebhookEvent).all()
    providers = {e.provider for e in events}
    assert providers == {"whatsapp", "pms"}


def test_webhook_idempotency(client, db):
    """Duplicate deliveries of the same provider_event_id must return 202, not 500."""
    from app.models.ops import WebhookEvent
    from sqlalchemy import select

    r1 = client.post("/v1/webhooks/whatsapp", json=WHATSAPP_PAYLOAD)
    assert r1.status_code == 202
    first_id = r1.json()["id"]

    r2 = client.post("/v1/webhooks/whatsapp", json=WHATSAPP_PAYLOAD)
    assert r2.status_code == 202
    assert r2.json()["id"] == first_id  # same event ID returned

    # Exactly one row exists in the database
    events = db.scalars(
        select(WebhookEvent).where(WebhookEvent.provider_event_id == "wamid.abc123")
    ).all()
    assert len(events) == 1


def test_webhook_unknown_payload_shape(client):
    """Any valid JSON should be accepted, even if fields are absent."""
    r = client.post("/v1/webhooks/custom", json={"arbitrary": "data", "nested": {"x": 1}})
    assert r.status_code == 202
