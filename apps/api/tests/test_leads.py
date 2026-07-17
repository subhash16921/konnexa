"""Story 3.1 — lead webhook endpoint: config create, ingest, dedupe, raw storage."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.security import generate_url_token, hash_url_token
from app.models.crm import Contact, ContactChannel
from app.models.leads import LeadWebhook
from app.models.ops import WebhookEvent

from .conftest import TEST_ORG_ID

# ── helpers ────────────────────────────────────────────────────────────────────

OWNER = {
    "org_name": "Lead Org",
    "org_slug": "lead-org",
    "full_name": "Lena Owner",
    "email": "lena@leadorg.com",
    "password": "str0ng-test-pw",
}


def _register(client, payload=OWNER):
    r = client.post("/v1/auth/register", json=payload)
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _make_config(db, org_id=TEST_ORG_ID, name="website", field_mapping=None, automation=None):
    """Seed a LeadWebhook row directly; returns (config, raw_token)."""
    raw_token, token_hash = generate_url_token()
    config = LeadWebhook(
        organization_id=org_id,
        name=name,
        token_hash=token_hash,
        field_mapping=field_mapping or {},
        automation=automation or {},
    )
    db.add(config)
    db.commit()
    return config, raw_token


def _post_lead(client, raw_token, payload):
    return client.post("/v1/leads/inbound", json=payload, headers=_auth(raw_token))


def _events(db):
    db.expire_all()
    return db.scalars(select(WebhookEvent).where(WebhookEvent.provider == "lead_webhook")).all()


def _contacts(db, org_id=TEST_ORG_ID):
    db.expire_all()
    return db.scalars(select(Contact).where(Contact.organization_id == org_id)).all()


def _channels(db, contact_id):
    db.expire_all()
    return db.scalars(select(ContactChannel).where(ContactChannel.contact_id == contact_id)).all()


# ── config creation (AC 1) ────────────────────────────────────────────────────


class TestCreateWebhookConfig:
    def test_create_returns_raw_token_exactly_once(self, client, db):
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={"name": "site-form", "field_mapping": {"tel": "phone"}},
            headers=_auth(token),
        )
        assert r.status_code == 201, r.text
        data = r.json()
        assert data["token"]
        assert data["url"].endswith("/v1/leads/inbound")
        assert data["field_mapping"] == {"tel": "phone"}

        db.expire_all()
        row = db.get(LeadWebhook, uuid.UUID(data["id"]))
        assert row.token_hash == hash_url_token(data["token"])
        assert row.token_hash != data["token"]  # raw never persisted

    def test_duplicate_name_conflicts(self, client):
        token = _register(client)
        client.post("/v1/leads/webhooks", json={"name": "dupe"}, headers=_auth(token))
        r = client.post("/v1/leads/webhooks", json={"name": "dupe"}, headers=_auth(token))
        assert r.status_code == 409

    def test_agent_role_forbidden(self, client):
        owner_token = _register(client)
        invite = client.post(
            "/v1/invites",
            json={"email": "bob@leadorg.com", "role": "agent"},
            headers=_auth(owner_token),
        ).json()["token"]
        agent_token = client.post(
            "/v1/auth/accept-invite",
            json={"token": invite, "full_name": "Bob Agent", "password": "str0ng-test-pw"},
        ).json()["access_token"]

        r = client.post("/v1/leads/webhooks", json={"name": "nope"}, headers=_auth(agent_token))
        assert r.status_code == 403

    def test_name_too_long_rejected(self, client):
        token = _register(client)
        r = client.post("/v1/leads/webhooks", json={"name": "x" * 73}, headers=_auth(token))
        assert r.status_code == 422

    def test_mapping_without_phone_target_rejected(self, client):
        # A non-empty mapping with no phone target would 422 every delivery —
        # must fail at config create, not brick the webhook silently.
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={"name": "no-phone", "field_mapping": {"email": "email"}},
            headers=_auth(token),
        )
        assert r.status_code == 422

    def test_mapping_with_empty_target_rejected(self, client):
        # An empty target would write contact.metadata[""] on every delivery.
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={"name": "empty-target", "field_mapping": {"tel": "phone", "lead_id": ""}},
            headers=_auth(token),
        )
        assert r.status_code == 422

    def test_mapping_with_duplicate_targets_rejected(self, client):
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={"name": "dupe-target", "field_mapping": {"tel": "phone", "mobile": "phone"}},
            headers=_auth(token),
        )
        assert r.status_code == 422


# ── ingestion: new phone (AC 2) ───────────────────────────────────────────────


class TestInboundNewLead:
    def test_new_phone_creates_contact_with_both_channels(self, client, db):
        config, raw = _make_config(
            db,
            field_mapping={"tel": "phone", "who": "name", "email": "email", "city": "city"},
        )
        r = _post_lead(
            client,
            raw,
            {"tel": "+919876543210", "who": "Meena K", "email": "m@x.in", "city": "Pune"},
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["created"] is True

        contacts = _contacts(db)
        assert len(contacts) == 1
        contact = contacts[0]
        assert str(contact.id) == body["contact_id"]
        assert contact.display_name == "Meena K"
        assert contact.source == "webhook:website"
        assert contact.lifecycle_stage == "lead"
        assert contact.metadata_["email"] == "m@x.in"
        assert contact.metadata_["city"] == "Pune"

        channels = _channels(db, contact.id)
        assert {(c.channel_type, c.channel_value) for c in channels} == {
            ("voice", "+919876543210"),
            ("whatsapp", "+919876543210"),
        }
        assert {c.channel_type for c in channels if c.is_primary} == {"voice"}

        events = _events(db)
        assert len(events) == 1
        assert events[0].organization_id == TEST_ORG_ID
        assert events[0].raw_payload["tel"] == "+919876543210"
        assert events[0].status == "processed"

    def test_default_mapping_accepts_common_keys(self, client, db):
        _, raw = _make_config(db, name="zapier")
        r = _post_lead(client, raw, {"mobile": "+919876500001", "full_name": "Ravi"})
        assert r.status_code == 201
        contact = _contacts(db)[0]
        assert contact.display_name == "Ravi"
        assert contact.source == "webhook:zapier"

    def test_phone_normalised_to_e164(self, client, db):
        _, raw = _make_config(db)
        r = _post_lead(client, raw, {"phone": "098765 43210"})
        assert r.status_code == 201
        contact = _contacts(db)[0]
        values = {c.channel_value for c in _channels(db, contact.id)}
        assert values == {"+919876543210"}

    def test_token_via_query_param(self, client, db):
        _, raw = _make_config(db)
        r = client.post(f"/v1/leads/inbound?token={raw}", json={"phone": "+919876500002"})
        assert r.status_code == 201

    def test_query_token_wins_when_foreign_bearer_header_present(self, client, db):
        # Some platforms force their own Authorization header onto webhooks;
        # that must not block a valid ?token= (header tried first, then query).
        _, raw = _make_config(db)
        r = client.post(
            f"/v1/leads/inbound?token={raw}",
            json={"phone": "+919876500003"},
            headers={"Authorization": "Bearer some-vendor-jwt"},
        )
        assert r.status_code == 201

    def test_lowercase_bearer_scheme_accepted(self, client, db):
        _, raw = _make_config(db)
        r = client.post(
            "/v1/leads/inbound",
            json={"phone": "+919876500004"},
            headers={"Authorization": f"bearer {raw}"},
        )
        assert r.status_code == 201

    def test_catch_all_webhook_cannot_squat_lead_idempotency_keys(self, client, db):
        # POST /v1/webhooks/{provider} must reject provider='lead_webhook' —
        # otherwise anonymous callers could pre-insert idempotency keys.
        r = client.post("/v1/webhooks/lead_webhook", json={"id": "squatted-key"})
        assert r.status_code == 404
        assert len(_events(db)) == 0


# ── ingestion: existing phone (AC 3) ──────────────────────────────────────────


class TestInboundExistingLead:
    def test_existing_phone_updates_without_duplicate(self, client, db):
        # Seed a contact known only by its whatsapp channel.
        seeded = Contact(
            organization_id=TEST_ORG_ID,
            display_name="Old Name",
            lifecycle_stage="lead",
            source="csv",
            consent_status="unknown",
            metadata_={"kept": "yes"},
        )
        db.add(seeded)
        db.flush()
        db.add(
            ContactChannel(
                organization_id=TEST_ORG_ID,
                contact_id=seeded.id,
                channel_type="whatsapp",
                channel_value="+919876543210",
                is_primary=True,
            )
        )
        db.commit()

        config, raw = _make_config(
            db, field_mapping={"phone": "phone", "name": "name", "email": "email"}
        )
        r = _post_lead(
            client, raw, {"phone": "+919876543210", "name": "New Name", "email": "n@x.in"}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["created"] is False
        assert body["contact_id"] == str(seeded.id)

        contacts = _contacts(db)
        assert len(contacts) == 1  # no duplicate (uq_contact_channel respected)
        contact = contacts[0]
        assert contact.display_name == "Old Name"  # first-touch attribution stays
        assert contact.source == "csv"
        assert contact.metadata_["email"] == "n@x.in"  # mapped fields merged
        assert contact.metadata_["kept"] == "yes"

        # The missing voice channel row was added alongside the existing whatsapp one.
        types = {c.channel_type for c in _channels(db, contact.id)}
        assert types == {"voice", "whatsapp"}

    def test_contact_known_only_by_sms_channel_is_deduped(self, client, db):
        # uq_contact_channel covers sms too — an sms-only contact must not
        # produce a duplicate when the same phone arrives via the webhook.
        seeded = Contact(
            organization_id=TEST_ORG_ID,
            display_name="SMS Only",
            lifecycle_stage="lead",
            consent_status="unknown",
        )
        db.add(seeded)
        db.flush()
        db.add(
            ContactChannel(
                organization_id=TEST_ORG_ID,
                contact_id=seeded.id,
                channel_type="sms",
                channel_value="+919876543210",
                is_primary=True,
            )
        )
        db.commit()

        _, raw = _make_config(db)
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 200
        assert r.json()["contact_id"] == str(seeded.id)
        assert len(_contacts(db)) == 1

    def test_soft_deleted_contact_is_revived(self, client, db):
        from datetime import UTC, datetime

        seeded = Contact(
            organization_id=TEST_ORG_ID,
            display_name="Deleted Lead",
            lifecycle_stage="lead",
            consent_status="unknown",
            deleted_at=datetime.now(UTC),
        )
        db.add(seeded)
        db.flush()
        db.add(
            ContactChannel(
                organization_id=TEST_ORG_ID,
                contact_id=seeded.id,
                channel_type="whatsapp",
                channel_value="+919876543210",
                is_primary=True,
            )
        )
        db.commit()

        _, raw = _make_config(db)
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 200
        assert r.json()["contact_id"] == str(seeded.id)
        db.expire_all()
        assert db.get(Contact, seeded.id).deleted_at is None  # visible again


# ── idempotency / replay (AC 2) ───────────────────────────────────────────────


class TestIdempotency:
    def test_replay_same_body_returns_original_without_duplicating(self, client, db):
        _, raw = _make_config(db)
        payload = {"phone": "+919876543210", "name": "Meena"}

        first = _post_lead(client, raw, payload)
        assert first.status_code == 201
        second = _post_lead(client, raw, payload)
        assert second.status_code == 200
        assert second.json()["contact_id"] == first.json()["contact_id"]

        assert len(_events(db)) == 1  # replay stored nothing new
        assert len(_contacts(db)) == 1

    def test_caller_event_id_wins_over_body_hash(self, client, db):
        _, raw = _make_config(db)
        r1 = _post_lead(client, raw, {"event_id": "e1", "phone": "+919876543210"})
        r2 = _post_lead(client, raw, {"event_id": "e2", "phone": "+919876543210"})
        assert r1.status_code == 201
        assert r2.status_code == 200  # same phone → dedupe, but distinct deliveries
        assert len(_events(db)) == 2
        assert len(_contacts(db)) == 1

    def test_same_event_id_is_a_replay(self, client, db):
        _, raw = _make_config(db)
        r1 = _post_lead(client, raw, {"event_id": "e1", "phone": "+919876543210"})
        r2 = _post_lead(client, raw, {"event_id": "e1", "phone": "+919876543210"})
        assert r1.status_code == 201
        assert r2.status_code == 200
        assert len(_events(db)) == 1

    def test_generic_id_key_is_not_a_delivery_id(self, client, db):
        # Vendors send constant form/page ids as "id" — distinct leads sharing
        # one must never be classified as replays of each other.
        _, raw = _make_config(db)
        r1 = _post_lead(client, raw, {"id": 42, "phone": "+919876543210"})
        r2 = _post_lead(client, raw, {"id": 42, "phone": "+919876543211"})
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert len(_contacts(db)) == 2
        assert len(_events(db)) == 2

    def test_long_event_ids_do_not_collide_after_hashing(self, client, db):
        _, raw = _make_config(db)
        shared_prefix = "A" * 143
        r1 = _post_lead(
            client, raw, {"event_id": shared_prefix + "X" * 17, "phone": "+919876543210"}
        )
        r2 = _post_lead(
            client, raw, {"event_id": shared_prefix + "Y" * 17, "phone": "+919876543211"}
        )
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert len(_contacts(db)) == 2

    def test_retry_after_invalid_delivery_can_succeed(self, client, db):
        # A failed delivery must not poison its idempotency key: vendor retries
        # with the same event_id (payload corrected) re-run ingestion.
        _, raw = _make_config(db)
        r1 = _post_lead(client, raw, {"event_id": "e9", "name": "No Phone Yet"})
        assert r1.status_code == 422
        events = _events(db)
        assert len(events) == 1
        assert events[0].status == "failed"

        r2 = _post_lead(client, raw, {"event_id": "e9", "phone": "+919876543210"})
        assert r2.status_code == 201, r2.text
        assert len(_contacts(db)) == 1
        events = _events(db)
        assert len(events) == 1  # same event row, now terminal-success
        assert events[0].status == "processed"


# ── failure paths (AC 4) ──────────────────────────────────────────────────────


class TestInboundFailures:
    def test_invalid_token_401_still_stores_raw(self, client, db):
        r = client.post(
            "/v1/leads/inbound", json={"phone": "+919876543210"}, headers=_auth("bogus-token")
        )
        assert r.status_code == 401
        events = _events(db)
        assert len(events) == 1
        assert events[0].organization_id is None
        assert events[0].raw_payload["phone"] == "+919876543210"

    def test_missing_token_401(self, client, db):
        r = client.post("/v1/leads/inbound", json={"phone": "+919876543210"})
        assert r.status_code == 401

    def test_missing_phone_422_with_field_errors_and_raw_stored(self, client, db):
        _, raw = _make_config(db)
        r = _post_lead(client, raw, {"name": "No Phone"})
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert detail[0]["loc"] == ["phone"]

        events = _events(db)
        assert len(events) == 1  # raw body kept for debugging
        assert events[0].raw_payload["name"] == "No Phone"
        assert events[0].status == "failed"  # terminal, not forever-pending
        assert len(_contacts(db)) == 0

    def test_oversized_body_rejected_without_storage(self, client, db):
        _, raw = _make_config(db)
        r = client.post(
            "/v1/leads/inbound",
            content=b'{"phone": "' + b"9" * (300 * 1024) + b'"}',
            headers={**_auth(raw), "Content-Type": "application/json"},
        )
        assert r.status_code == 413
        assert len(_events(db)) == 0

    def test_array_payload_gets_explicit_shape_error(self, client, db):
        _, raw = _make_config(db)
        r = _post_lead(client, raw, [{"phone": "+919876543210"}])
        assert r.status_code == 422
        assert "JSON object" in r.json()["detail"][0]["msg"]

    def test_unparseable_phone_422(self, client, db):
        _, raw = _make_config(db)
        r = _post_lead(client, raw, {"phone": "not-a-number"})
        assert r.status_code == 422
        assert len(_events(db)) == 1

    def test_malformed_json_422_still_stores_raw(self, client, db):
        _, raw = _make_config(db)
        r = client.post(
            "/v1/leads/inbound",
            content=b"this is not json",
            headers={**_auth(raw), "Content-Type": "application/json"},
        )
        assert r.status_code == 422
        events = _events(db)
        assert len(events) == 1
        assert events[0].raw_payload["_raw"] == "this is not json"

    def test_delivery_health_stamped_on_config(self, client, db):
        config, raw = _make_config(db)
        _post_lead(client, raw, {"phone": "+919876543210"})
        db.expire_all()
        row = db.get(LeadWebhook, config.id)
        assert row.last_delivery_status == "ok"
        assert row.last_delivery_at is not None

        _post_lead(client, raw, {"name": "no phone"})
        db.expire_all()
        row = db.get(LeadWebhook, config.id)
        assert row.last_delivery_status == "invalid"


class TestCreateRaceSelfHeal:
    def test_lost_channel_race_merges_onto_winner(self, client, db, monkeypatch):
        """Simulates two concurrent first-time deliveries for one phone.

        The loser's phone lookup reads stale state (None) while the winner's
        contact+channels already exist; the loser's channel inserts conflict
        and it must merge onto the winner instead of committing a zero-channel
        orphan contact.
        """
        from app.services import lead_ingest as li

        winner = Contact(
            organization_id=TEST_ORG_ID,
            display_name="Winner",
            lifecycle_stage="lead",
            consent_status="unknown",
        )
        db.add(winner)
        db.flush()
        for channel_type, primary in (("voice", True), ("whatsapp", False)):
            db.add(
                ContactChannel(
                    organization_id=TEST_ORG_ID,
                    contact_id=winner.id,
                    channel_type=channel_type,
                    channel_value="+919876543210",
                    is_primary=primary,
                )
            )
        db.commit()

        real = li.find_contact_by_phone
        calls = {"n": 0}

        def stale_first_lookup(db_, org_id, e164):
            calls["n"] += 1
            if calls["n"] == 1:
                return None  # stale read: winner not visible yet
            return real(db_, org_id, e164)

        monkeypatch.setattr(li, "find_contact_by_phone", stale_first_lookup)

        _, raw = _make_config(db)
        r = _post_lead(client, raw, {"phone": "+919876543210", "email": "late@x.in"})
        assert r.status_code == 200, r.text
        assert r.json()["contact_id"] == str(winner.id)
        assert len(_contacts(db)) == 1  # no zero-channel orphan committed
        db.expire_all()
        assert db.get(Contact, winner.id).metadata_["email"] == "late@x.in"


# ── management endpoints (Story 3.3) ──────────────────────────────────────────


class TestWebhookManagement:
    def test_list_returns_own_configs_without_token_material(self, client, db):
        token = _register(client)
        created = client.post(
            "/v1/leads/webhooks", json={"name": "mine"}, headers=_auth(token)
        ).json()
        _make_config(db, name="decoy-other-org")  # TEST_ORG_ID ≠ registered org

        r = client.get("/v1/leads/webhooks", headers=_auth(token))
        assert r.status_code == 200
        items = r.json()
        assert [i["name"] for i in items] == ["mine"]
        assert "token" not in items[0] and "token_hash" not in items[0]
        assert items[0]["id"] == created["id"]
        assert items[0]["last_delivery_status"] is None

    def test_delete_revokes_token_immediately(self, client, db):
        token = _register(client)
        created = client.post(
            "/v1/leads/webhooks", json={"name": "kill-me"}, headers=_auth(token)
        ).json()

        r = client.delete(f"/v1/leads/webhooks/{created['id']}", headers=_auth(token))
        assert r.status_code == 204
        assert client.get("/v1/leads/webhooks", headers=_auth(token)).json() == []
        # The raw token no longer authenticates the inbound endpoint.
        r = _post_lead(client, created["token"], {"phone": "+919876543210"})
        assert r.status_code == 401

    def test_foreign_org_webhook_404(self, client, db):
        token = _register(client)
        config, _ = _make_config(db)  # belongs to TEST_ORG_ID
        assert (
            client.delete(f"/v1/leads/webhooks/{config.id}", headers=_auth(token)).status_code
            == 404
        )
        assert (
            client.get(
                f"/v1/leads/webhooks/{config.id}/deliveries", headers=_auth(token)
            ).status_code
            == 404
        )
        db.expire_all()
        assert db.get(LeadWebhook, config.id) is not None  # not deleted

    def test_agent_role_forbidden_on_management(self, client):
        owner_token = _register(client)
        invite = client.post(
            "/v1/invites",
            json={"email": "amy@leadorg.com", "role": "agent"},
            headers=_auth(owner_token),
        ).json()["token"]
        agent_token = client.post(
            "/v1/auth/accept-invite",
            json={"token": invite, "full_name": "Amy Agent", "password": "str0ng-test-pw"},
        ).json()["access_token"]

        assert client.get("/v1/leads/webhooks", headers=_auth(agent_token)).status_code == 403
        assert (
            client.delete(
                f"/v1/leads/webhooks/{uuid.uuid4()}", headers=_auth(agent_token)
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/v1/leads/webhooks/{uuid.uuid4()}/deliveries", headers=_auth(agent_token)
            ).status_code
            == 403
        )

    def test_deliveries_scoped_capped_and_newest_first(self, client, db):
        token = _register(client)
        created = client.post(
            "/v1/leads/webhooks", json={"name": "busy"}, headers=_auth(token)
        ).json()
        # Decoy deliveries on another org's config must never appear.
        decoy_config, decoy_raw = _make_config(db, name="decoy")
        _post_lead(client, decoy_raw, {"phone": "+919876500009"})

        for i in range(12):
            r = _post_lead(client, created["token"], {"event_id": f"d{i}", "phone": "invalid"})
            assert r.status_code == 422  # failed deliveries still count as deliveries

        r = client.get(f"/v1/leads/webhooks/{created['id']}/deliveries", headers=_auth(token))
        assert r.status_code == 200
        items = r.json()
        assert len(items) == 10  # capped
        assert all(i["status"] == "failed" for i in items)
        assert all(i["raw_payload"]["phone"] == "invalid" for i in items)
        received = [i["received_at"] for i in items]
        assert received == sorted(received, reverse=True)  # newest first
        ids = {i["raw_payload"].get("event_id") for i in items}
        assert "d11" in ids and "d0" not in ids  # the oldest two fell off


# ── post-ingestion automation (Story 3.2, FR-10) ──────────────────────────────


def _make_member(db, email, role="agent", org_id=TEST_ORG_ID, status="active"):
    from app.models.identity import Membership, User

    user = User(email=email, full_name=email.split("@")[0])
    db.add(user)
    db.flush()
    db.add(Membership(organization_id=org_id, user_id=user.id, role=role, status=status))
    db.commit()
    return user


def _make_campaign(db, org_id=TEST_ORG_ID, campaign_type="whatsapp", **kwargs):
    from app.models.templates import Campaign

    campaign = Campaign(organization_id=org_id, name="Drip", campaign_type=campaign_type, **kwargs)
    db.add(campaign)
    db.commit()
    return campaign


def _tasks(db, org_id=TEST_ORG_ID):
    from app.models.crm import Task

    db.expire_all()
    return db.scalars(
        select(Task).where(Task.organization_id == org_id).order_by(Task.created_at, Task.id)
    ).all()


def _recipients(db, campaign_id):
    from app.models.templates import CampaignRecipient

    db.expire_all()
    return db.scalars(
        select(CampaignRecipient).where(CampaignRecipient.campaign_id == campaign_id)
    ).all()


@pytest.fixture
def _leads_fake_redis(monkeypatch):
    """Deterministic round-robin pointer for automation tests."""
    import fakeredis

    from app.core import redis as _core_redis

    r = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(_core_redis, "get_redis", lambda: r)
    return r


TASK_AUTOMATION = {"task": {"enabled": True, "title": "Follow up {name} ({phone})"}}


class TestAutoTask:
    @pytest.fixture(autouse=True)
    def _bench_standing_owner(self, db, org):
        """conftest's standing owner (behind ORG_HEADERS' token) is an active
        member and would join the round-robin rotation — bench them so these
        tests keep controlling exactly who is assignable."""
        from app.models.identity import Membership as _M
        from tests.conftest import TEST_OWNER_ID

        m = db.scalar(select(_M).where(_M.user_id == TEST_OWNER_ID))
        m.status = "inactive"
        db.commit()

    def test_new_lead_creates_rendered_assigned_task(self, client, db, _leads_fake_redis):
        agent = _make_member(db, "a1@t.co")
        _, raw = _make_config(db, automation=TASK_AUTOMATION)
        r = _post_lead(client, raw, {"phone": "+919876543210", "name": "Meena"})
        assert r.status_code == 201

        tasks = _tasks(db)
        assert len(tasks) == 1
        task = tasks[0]
        assert task.title == "Follow up Meena (+919876543210)"
        assert str(task.contact_id) == r.json()["contact_id"]
        assert task.status == "open"
        assert task.assigned_to_user_id == agent.id

    def test_round_robin_alternates_between_active_agents(self, client, db, _leads_fake_redis):
        a1 = _make_member(db, "a1@t.co")
        a2 = _make_member(db, "a2@t.co")
        _make_member(db, "viewer@t.co", role="viewer")  # never assigned
        _make_member(db, "inactive@t.co", status="inactive")  # never assigned
        _, raw = _make_config(db, automation=TASK_AUTOMATION)

        _post_lead(client, raw, {"phone": "+919876543210"})
        _post_lead(client, raw, {"phone": "+919876543211"})
        _post_lead(client, raw, {"phone": "+919876543212"})

        assignees = [t.assigned_to_user_id for t in _tasks(db)]
        assert len(assignees) == 3
        assert set(assignees) == {a1.id, a2.id}  # only the two active agents
        assert assignees[0] != assignees[1]  # alternation, not repetition

    def test_org_without_members_gets_unassigned_task(self, client, db, _leads_fake_redis):
        _, raw = _make_config(db, automation=TASK_AUTOMATION)
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201
        tasks = _tasks(db)
        assert len(tasks) == 1
        assert tasks[0].assigned_to_user_id is None

    def test_existing_phone_delivery_creates_no_second_task(self, client, db, _leads_fake_redis):
        _make_member(db, "a1@t.co")
        _, raw = _make_config(db, automation=TASK_AUTOMATION)
        _post_lead(client, raw, {"phone": "+919876543210"})
        r = _post_lead(client, raw, {"event_id": "again", "phone": "+919876543210"})
        assert r.status_code == 200
        assert len(_tasks(db)) == 1  # dedupe update ≠ new lead

    def test_unknown_placeholder_stays_literal(self, client, db, _leads_fake_redis):
        _, raw = _make_config(
            db, automation={"task": {"enabled": True, "title": "Lead {bogus} {name}"}}
        )
        _post_lead(client, raw, {"phone": "+919876543210", "name": "Ravi"})
        assert _tasks(db)[0].title == "Lead {bogus} Ravi"

    def test_format_specs_render_literally_never_allocate(self, client, db, _leads_fake_redis):
        # str.format semantics would allocate gigabytes for {name:>2000000000}
        # and raise on {0}; the regex renderer must treat both as literal text.
        _, raw = _make_config(
            db,
            automation={"task": {"enabled": True, "title": "X {name:>2000000000} {0} {name}"}},
        )
        r = _post_lead(client, raw, {"phone": "+919876543210", "name": "Ravi"})
        assert r.status_code == 201
        assert _tasks(db)[0].title == "X {name:>2000000000} {0} Ravi"

    def test_string_false_enabled_is_not_truthy(self, client, db, _leads_fake_redis):
        # Hand-edited/legacy rows: only bool True enables the task step.
        _, raw = _make_config(db, automation={"task": {"enabled": "false", "title": "x"}})
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201
        assert len(_tasks(db)) == 0


class TestCampaignEnrolment:
    def test_new_lead_becomes_pending_recipient(self, client, db, _leads_fake_redis):
        campaign = _make_campaign(db)
        _, raw = _make_config(db, automation={"campaign_id": str(campaign.id)})
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201

        recipients = _recipients(db, campaign.id)
        assert len(recipients) == 1
        assert recipients[0].status == "pending"
        assert str(recipients[0].contact_id) == r.json()["contact_id"]

    def test_dnc_phone_skipped_with_reason(self, client, db, _leads_fake_redis):
        from app.models.dialler import DNCEntry

        db.add(DNCEntry(organization_id=TEST_ORG_ID, phone="+919876543210", source="manual"))
        db.commit()
        campaign = _make_campaign(db)
        config, raw = _make_config(db, automation={"campaign_id": str(campaign.id)})

        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201  # contact still created
        assert len(_recipients(db, campaign.id)) == 0
        events = _events(db)
        assert "dnc" in (events[0].error or "")
        # A skip is not a delivery failure: ingestion stays terminal-success.
        assert events[0].status == "processed"
        db.expire_all()
        assert db.get(LeadWebhook, config.id).last_delivery_status == "ok"

    def test_finished_campaign_skipped_with_status_reason(self, client, db, _leads_fake_redis):
        # Status drift after config creation: recipients on a completed
        # campaign are never sent — must skip with a recorded reason.
        campaign = _make_campaign(db, status="completed")
        _, raw = _make_config(db, automation={"campaign_id": str(campaign.id)})
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201
        assert len(_recipients(db, campaign.id)) == 0
        assert "campaign_status completed" in (_events(db)[0].error or "")

    def test_junk_campaign_id_shape_does_not_kill_task_step(self, client, db, _leads_fake_redis):
        _make_member(db, "a1@t.co")
        _, raw = _make_config(
            db,
            automation={"task": {"enabled": True, "title": "T {name}"}, "campaign_id": 42},
        )
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201
        assert len(_tasks(db)) == 1  # task step unaffected by the junk id
        assert "campaign_missing" in (_events(db)[0].error or "")

    def test_task_survives_entitlement_check_rollback(self, client, db, _leads_fake_redis):
        # check_entitlement's DB-failure path rolls back the shared session;
        # the task step commits first, so it must survive (review finding).
        from app.services import entitlements as ent

        campaign = _make_campaign(db)
        _make_member(db, "a1@t.co")
        _, raw = _make_config(
            db,
            automation={"task": {"enabled": True, "title": "T"}, "campaign_id": str(campaign.id)},
        )

        def rollback_and_deny(session, org_id, service):
            session.rollback()
            return False

        import unittest.mock as mock

        with mock.patch.object(ent, "check_entitlement", rollback_and_deny):
            r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201
        assert len(_tasks(db)) == 1  # committed before the enrolment step
        assert len(_recipients(db, campaign.id)) == 0
        assert "entitlement_missing" in (_events(db)[0].error or "")

    def test_already_enrolled_guard_direct(self, db, org, _leads_fake_redis):
        # Unreachable through the created-gate in normal flow; exercised
        # directly so a future second writer (manual enrolment UI) is covered.
        from app.services.lead_ingest import _enrol_in_campaign

        campaign = _make_campaign(db)
        config, _ = _make_config(db, automation={"campaign_id": str(campaign.id)})
        contact = Contact(
            organization_id=TEST_ORG_ID,
            display_name="X",
            lifecycle_stage="lead",
            consent_status="unknown",
        )
        db.add(contact)
        db.commit()

        assert _enrol_in_campaign(db, config, contact, "+919876543210", campaign.id) is None
        db.commit()
        skip = _enrol_in_campaign(db, config, contact, "+919876543210", campaign.id)
        assert skip == "enrolment_skipped: already_enrolled"
        assert len(_recipients(db, campaign.id)) == 1

    def test_missing_entitlement_skips_enrolment(self, client, db, _leads_fake_redis):
        # The sixth AD-3 boundary (lead auto-enrolment): org without the
        # campaign channel's outbound service must not enrol — silently, with
        # the reason recorded (the poster is not the tenant; no 403).
        import uuid as _uuid

        from app.models.identity import Organization

        bare_org = Organization(id=_uuid.uuid4(), name="Bare Org", slug="bare-org-leads")
        db.add(bare_org)
        db.commit()  # zero entitlement grants

        campaign = _make_campaign(db, org_id=bare_org.id)
        _, raw = _make_config(db, org_id=bare_org.id, automation={"campaign_id": str(campaign.id)})
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201  # ingestion unaffected
        assert len(_recipients(db, campaign.id)) == 0
        events = _events(db)
        assert "entitlement_missing whatsapp:outbound" in (events[0].error or "")

    def test_deleted_campaign_skipped_contact_survives(self, client, db, _leads_fake_redis):
        from datetime import UTC, datetime

        campaign = _make_campaign(db, deleted_at=datetime.now(UTC))
        _, raw = _make_config(db, automation={"campaign_id": str(campaign.id)})
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201
        assert len(_contacts(db)) == 1
        assert len(_recipients(db, campaign.id)) == 0
        assert "campaign_missing" in (_events(db)[0].error or "")

    def test_no_duplicate_recipient(self, client, db, _leads_fake_redis):
        from app.models.templates import CampaignRecipient

        campaign = _make_campaign(db)
        _, raw = _make_config(db, automation={"campaign_id": str(campaign.id)})
        # First lead enrols; seed a second contact already enrolled via the
        # same phone-flow to prove the already-enrolled guard.
        _post_lead(client, raw, {"phone": "+919876543210"})
        assert len(_recipients(db, campaign.id)) == 1
        # Same phone again with a new event id — dedupe update, no re-enrol.
        _post_lead(client, raw, {"event_id": "r2", "phone": "+919876543210"})
        db.expire_all()
        assert len(_recipients(db, campaign.id)) == 1
        assert len(db.scalars(select(CampaignRecipient)).all()) == 1  # nothing hidden elsewhere


class TestAutomationFailSafe:
    def test_automation_crash_never_breaks_ingestion(
        self, client, db, _leads_fake_redis, monkeypatch
    ):
        from app.services import lead_ingest as li

        def boom(*args, **kwargs):
            raise RuntimeError("automation exploded")

        monkeypatch.setattr(li, "_auto_task", boom)
        _, raw = _make_config(db, automation=TASK_AUTOMATION)
        r = _post_lead(client, raw, {"phone": "+919876543210"})
        assert r.status_code == 201  # NFR-2: contact created regardless
        assert len(_contacts(db)) == 1
        assert len(_tasks(db)) == 0
        assert "automation_failed" in (_events(db)[0].error or "")

    def test_bad_campaign_id_rejected_at_create(self, client):
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={"name": "bad-camp", "automation": {"campaign_id": "not-a-uuid"}},
            headers=_auth(token),
        )
        assert r.status_code == 422

    def test_unknown_campaign_rejected_at_create(self, client):
        # A UUID that isn't one of this org's campaigns would brick enrolment
        # silently forever — must fail at create.
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={"name": "ghost-camp", "automation": {"campaign_id": str(uuid.uuid4())}},
            headers=_auth(token),
        )
        assert r.status_code == 422

    def test_format_spec_title_rejected_at_create(self, client):
        token = _register(client)
        for title in ("Call {name:>2000000000}", "Lead {0}", "Hi {name!r}"):
            r = client.post(
                "/v1/leads/webhooks",
                json={
                    "name": f"t-{len(title)}",
                    "automation": {"task": {"enabled": True, "title": title}},
                },
                headers=_auth(token),
            )
            assert r.status_code == 422, title

    def test_automation_typo_key_rejected_at_create(self, client):
        # {"enable": true} silently disabling automation is the failure mode
        # extra="forbid" exists to prevent.
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={"name": "typo", "automation": {"task": {"enable": True}}},
            headers=_auth(token),
        )
        assert r.status_code == 422

    def test_automation_contract_normalised_at_create(self, client, db):
        token = _register(client)
        r = client.post(
            "/v1/leads/webhooks",
            json={
                "name": "auto",
                "automation": {"task": {"enabled": True, "title": "Call {name}"}},
            },
            headers=_auth(token),
        )
        assert r.status_code == 201
        assert r.json()["automation"] == {"task": {"enabled": True, "title": "Call {name}"}}


# ── tenancy (NFR-1) ───────────────────────────────────────────────────────────


class TestCrossOrgIsolation:
    def test_token_scopes_ingestion_to_its_own_org(self, client, db):
        from app.models.identity import Organization

        other_org = Organization(id=uuid.uuid4(), name="Other Org", slug="other-org")
        db.add(other_org)
        db.commit()

        _, raw_other = _make_config(db, org_id=other_org.id, name="other-site")
        r = _post_lead(client, raw_other, {"phone": "+919876543210"})
        assert r.status_code == 201

        assert len(_contacts(db, other_org.id)) == 1
        assert len(_contacts(db, TEST_ORG_ID)) == 0

    def test_identical_bodies_across_orgs_do_not_collide(self, client, db):
        from app.models.identity import Organization

        other_org = Organization(id=uuid.uuid4(), name="Other Org 2", slug="other-org-2")
        db.add(other_org)
        db.commit()

        _, raw_a = _make_config(db, name="site-a")
        _, raw_b = _make_config(db, org_id=other_org.id, name="site-b")
        payload = {"phone": "+919876543210", "name": "Same Body"}

        assert _post_lead(client, raw_a, payload).status_code == 201
        # Same body, different config: per-config idempotency key → NOT a replay.
        assert _post_lead(client, raw_b, payload).status_code == 201
        assert len(_events(db)) == 2
