from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app
from app.models.crm import Contact, ContactChannel, ContactTag, Tag
from app.models.dialler import DNCEntry
from app.models.templates import CampaignRecipient


@pytest.fixture
def aclient(db):
    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def setup(aclient, db):
    r = aclient.post(
        "/v1/auth/register",
        json={
            "org_name": "Audience Org",
            "org_slug": f"aud-{uuid.uuid4().hex[:8]}",
            "full_name": "Aud Admin",
            "email": f"aud-{uuid.uuid4().hex[:8]}@example.com",
            "password": "audience-pass-1",
        },
    )
    assert r.status_code == 201
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    org_id = aclient.get("/v1/auth/me", headers=headers).json()["organization_id"]
    camp = aclient.post(
        "/v1/campaigns",
        json={"name": "Blast", "campaign_type": "whatsapp"},
        headers=headers,
    ).json()

    def contact(name, *, stage="lead", source=None, phone=None, tag=None):
        c = Contact(
            organization_id=org_id, display_name=name, lifecycle_stage=stage, source=source
        )
        db.add(c)
        db.flush()
        if phone:
            db.add(
                ContactChannel(
                    organization_id=org_id,
                    contact_id=c.id,
                    channel_type="whatsapp",
                    channel_value=phone,
                    is_primary=True,
                )
            )
        if tag:
            db.add(ContactTag(contact_id=c.id, tag_id=tag))
        db.commit()
        return c

    return aclient, headers, org_id, camp, contact


def test_enrols_by_stage_with_dnc_flag_and_idempotency(setup, db):
    aclient, headers, org_id, camp, contact = setup
    lead1 = contact("Lead One", stage="lead", phone="+919800000001")
    contact("Lead Two", stage="lead", phone="+919800000002")
    contact("Customer", stage="customer", phone="+919800000003")
    db.add(DNCEntry(organization_id=org_id, phone="+919800000001", source="manual"))
    db.commit()

    r = aclient.post(
        f"/v1/campaigns/{camp['id']}/audience",
        json={"lifecycle_stage": "lead"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body == {
        "matched": 2,
        "enrolled": 2,
        "skipped_already_enrolled": 0,
        "flagged_dnc": 1,
    }
    dnc_row = db.query(CampaignRecipient).filter_by(contact_id=lead1.id).one()
    assert dnc_row.is_dnc is True

    # Re-running is additive-idempotent: nobody enrolled twice.
    r2 = aclient.post(
        f"/v1/campaigns/{camp['id']}/audience",
        json={"lifecycle_stage": "lead"},
        headers=headers,
    )
    assert r2.json()["enrolled"] == 0
    assert r2.json()["skipped_already_enrolled"] == 2


def test_preview_counts_without_enrolling(setup, db):
    aclient, headers, org_id, camp, contact = setup
    contact("Lead", stage="lead")
    r = aclient.post(
        f"/v1/campaigns/{camp['id']}/audience",
        json={"lifecycle_stage": "lead", "preview": True},
        headers=headers,
    )
    assert r.json()["matched"] == 1
    assert db.query(CampaignRecipient).filter_by(campaign_id=camp["id"]).count() == 0


def test_tag_filter_and_empty_filter_rejected(setup, db):
    aclient, headers, org_id, camp, contact = setup
    tag = Tag(organization_id=org_id, name="vip")
    db.add(tag)
    db.flush()
    contact("Tagged", tag=tag.id)
    contact("Untagged")

    r = aclient.post(
        f"/v1/campaigns/{camp['id']}/audience",
        json={"tag_ids": [str(tag.id)]},
        headers=headers,
    )
    assert r.json()["enrolled"] == 1

    r = aclient.post(f"/v1/campaigns/{camp['id']}/audience", json={}, headers=headers)
    assert r.status_code == 422
