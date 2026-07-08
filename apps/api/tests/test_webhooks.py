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
    client.post("/v1/webhooks/crm", json={"event_id": "crm-1", "event": "deal.created"})

    events = db.query(WebhookEvent).all()
    providers = {e.provider for e in events}
    assert providers == {"whatsapp", "crm"}


def test_webhook_idempotency(client, db):
    """Duplicate deliveries of the same provider_event_id must return 202, not 500."""
    from sqlalchemy import select

    from app.models.ops import WebhookEvent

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


# ── CTWA ad attribution on inbound WhatsApp (Story 3.4, FR-11) ────────────────


def _seed_whatsapp_account(db, org_id, number="+16168982171"):
    from app.models.messaging import ChannelAccount

    account = ChannelAccount(
        organization_id=org_id,
        channel_type="whatsapp",
        provider="twilio",
        provider_account_id=number,
        status="active",
    )
    db.add(account)
    db.commit()
    return account


def _inbound_whatsapp(client, from_number, extra=None, sid="SM-ctwa-1"):
    form = {
        "MessageSid": sid,
        "From": f"whatsapp:{from_number}",
        "To": "whatsapp:+16168982171",
        "Body": "Hi, fees for class 10?",
        **(extra or {}),
    }
    return client.post("/v1/webhooks/twilio", data=form)


REFERRAL = {
    "ReferralSourceId": "ad-1234",
    "ReferralHeadline": "Admissions open!",
    "ReferralSourceUrl": "https://fb.me/ad-1234",
    "ReferralSourceType": "ad",
}


def test_ctwa_referral_stamps_contact_and_conversation(client, db, org):
    from sqlalchemy import select

    from app.models.crm import Contact
    from app.models.messaging import Conversation

    _seed_whatsapp_account(db, org.id)
    r = _inbound_whatsapp(client, "+919876543210", extra=REFERRAL)
    assert r.status_code == 204

    db.expire_all()
    contact = db.scalars(select(Contact).where(Contact.organization_id == org.id)).one()
    assert contact.source == "ctwa"
    assert contact.metadata_["ctwa"]["sourceid"] == "ad-1234"
    assert contact.metadata_["ctwa"]["headline"] == "Admissions open!"
    assert contact.metadata_["ctwa"]["sourceurl"] == "https://fb.me/ad-1234"

    conv = db.scalars(select(Conversation).where(Conversation.contact_id == contact.id)).one()
    assert conv.metadata_["ctwa"]["sourceid"] == "ad-1234"


def test_inbound_without_referral_unchanged(client, db, org):
    from sqlalchemy import select

    from app.models.crm import Contact
    from app.models.messaging import Conversation, Message

    _seed_whatsapp_account(db, org.id)
    r = _inbound_whatsapp(client, "+919876543211", sid="SM-plain-1")
    assert r.status_code == 204

    db.expire_all()
    contact = db.scalars(select(Contact).where(Contact.organization_id == org.id)).one()
    assert contact.source is None  # regression: no stamp without referral
    assert contact.metadata_ == {}
    conv = db.scalars(select(Conversation).where(Conversation.contact_id == contact.id)).one()
    assert conv.metadata_ == {}
    assert db.scalars(select(Message)).one().body == "Hi, fees for class 10?"


def test_ctwa_never_overwrites_existing_source(client, db, org):
    from sqlalchemy import select

    from app.models.crm import Contact, ContactChannel

    _seed_whatsapp_account(db, org.id)
    existing = Contact(
        organization_id=org.id,
        display_name="Webhook Lead",
        source="webhook:website",
        lifecycle_stage="lead",
        consent_status="unknown",
    )
    db.add(existing)
    db.flush()
    db.add(
        ContactChannel(
            organization_id=org.id,
            contact_id=existing.id,
            channel_type="whatsapp",
            channel_value="+919876543212",
            is_primary=True,
        )
    )
    db.commit()

    r = _inbound_whatsapp(client, "+919876543212", extra=REFERRAL, sid="SM-ctwa-2")
    assert r.status_code == 204

    db.expire_all()
    contact = db.scalars(select(Contact).where(Contact.id == existing.id)).one()
    assert contact.source == "webhook:website"  # first-touch attribution kept
    assert contact.metadata_["ctwa"]["sourceid"] == "ad-1234"  # metadata still stamped


def test_sms_with_stray_referral_params_ignored(client, db, org):
    from sqlalchemy import select

    from app.models.crm import Contact
    from app.models.messaging import ChannelAccount

    db.add(
        ChannelAccount(
            organization_id=org.id,
            channel_type="sms",
            provider="twilio",
            provider_account_id="+16168982172",
            status="active",
        )
    )
    db.commit()

    form = {
        "MessageSid": "SM-sms-1",
        "From": "+919876543213",
        "To": "+16168982172",
        "Body": "hello",
        **REFERRAL,
    }
    r = client.post("/v1/webhooks/twilio", data=form)
    assert r.status_code == 204

    db.expire_all()
    contact = db.scalars(select(Contact).where(Contact.organization_id == org.id)).one()
    assert contact.source is None  # whatsapp-only guard
    assert contact.metadata_ == {}


def test_second_ctwa_click_does_not_rewrite_first_ad(client, db, org):
    # First-touch for the payload too: the recorded "which ad acquired this
    # lead" answer must not silently change on a later click.
    from sqlalchemy import select

    from app.models.crm import Contact

    _seed_whatsapp_account(db, org.id)
    _inbound_whatsapp(client, "+919876543214", extra=REFERRAL, sid="SM-first-ad")
    second_ad = {**REFERRAL, "ReferralSourceId": "ad-9999"}
    _inbound_whatsapp(client, "+919876543214", extra=second_ad, sid="SM-second-ad")

    db.expire_all()
    contact = db.scalars(select(Contact).where(Contact.organization_id == org.id)).one()
    assert contact.metadata_["ctwa"]["sourceid"] == "ad-1234"


def test_unknown_referral_params_dropped_and_values_capped(client, db, org):
    from sqlalchemy import select

    from app.models.crm import Contact

    _seed_whatsapp_account(db, org.id)
    extra = {
        "ReferralSourceId": "ad-1",
        "Referral": "junk-bare-key",
        "ReferralInjected": "not-in-allowlist",
        "ReferralHeadline": "H" * 2000,
    }
    r = _inbound_whatsapp(client, "+919876543215", extra=extra, sid="SM-alw-1")
    assert r.status_code == 204

    db.expire_all()
    contact = db.scalars(select(Contact).where(Contact.organization_id == org.id)).one()
    ctwa = contact.metadata_["ctwa"]
    assert set(ctwa) == {"sourceid", "headline"}  # allowlist only, no "" key
    assert len(ctwa["headline"]) == 512  # value cap


def test_blank_source_not_reclassified_to_ctwa(client, db, org):
    from sqlalchemy import select

    from app.models.crm import Contact, ContactChannel

    _seed_whatsapp_account(db, org.id)
    blanked = Contact(
        organization_id=org.id,
        display_name="Blanked",
        source="",
        lifecycle_stage="lead",
        consent_status="unknown",
    )
    db.add(blanked)
    db.flush()
    db.add(
        ContactChannel(
            organization_id=org.id,
            contact_id=blanked.id,
            channel_type="whatsapp",
            channel_value="+919876543216",
            is_primary=True,
        )
    )
    db.commit()

    _inbound_whatsapp(client, "+919876543216", extra=REFERRAL, sid="SM-blank-1")
    db.expire_all()
    contact = db.scalars(select(Contact).where(Contact.id == blanked.id)).one()
    assert contact.source == ""  # deliberately blanked stays blanked
    assert contact.metadata_["ctwa"]["sourceid"] == "ad-1234"


def test_contact_metadata_survives_list_cache_hit(client, db, org):
    # The contacts list cache round-trips dumped dicts (key "metadata");
    # validation must accept both the ORM attr and the dumped key or every
    # cache-hit response silently blanks attribution (review finding).
    import fakeredis

    from app.core.redis import get_redis
    from app.main import app

    from .conftest import ORG_HEADERS

    # Hermetic cache: the real Redis would leak this org's cached list into
    # later tests (the per-test DB truncation doesn't clear it).
    fake = fakeredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake
    try:
        _seed_whatsapp_account(db, org.id)
        _inbound_whatsapp(client, "+919876543217", extra=REFERRAL, sid="SM-cache-1")

        first = client.get("/v1/contacts", headers=ORG_HEADERS).json()
        second = client.get("/v1/contacts", headers=ORG_HEADERS).json()  # cache hit
        assert first[0]["metadata"]["ctwa"]["sourceid"] == "ad-1234"
        assert second[0]["metadata"]["ctwa"]["sourceid"] == "ad-1234"
    finally:
        app.dependency_overrides.pop(get_redis, None)
