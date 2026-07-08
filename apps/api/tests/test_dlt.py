"""Story 4.1 — DLT metadata + SMS campaign activation gating (FR-12, AD-8)."""

from __future__ import annotations

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.core.redis import get_redis
from app.db.session import get_db
from app.main import app

REGISTER = {
    "org_name": "DLT Org",
    "org_slug": "dlt-org",
    "full_name": "Admin",
    "email": "admin@dlt-org.com",
    "password": "supersecret123",
}


@pytest.fixture
def dclient(db):
    def _get_db():
        yield db

    fake = fakeredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_redis] = lambda: fake
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def auth(dclient, db):
    r = dclient.post("/v1/auth/register", json=REGISTER)
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = dclient.get("/v1/auth/me", headers=headers).json()

    # Trial grants exclude sms:outbound — grant everything so DLT (not
    # entitlements) is the gate under test.
    import uuid as _uuid

    from app.models.entitlements import OrgEntitlement
    from app.services.entitlements import SERVICES, invalidate_entitlements

    org_id = _uuid.UUID(me["organization_id"])
    existing = {e.service for e in db.query(OrgEntitlement).filter_by(organization_id=org_id).all()}
    for service in sorted(SERVICES - existing):
        db.add(OrgEntitlement(organization_id=org_id, service=service, granted=True))
    db.query(OrgEntitlement).filter_by(organization_id=org_id).update({"granted": True})
    db.commit()
    invalidate_entitlements(org_id)
    return headers, me["organization_id"]


def _make_template(dclient, headers, **overrides):
    payload = {"name": "SMS blast", "kind": "sms", "body": "Hello {{name}}", **overrides}
    r = dclient.post("/v1/templates", json=payload, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _make_campaign(dclient, headers, campaign_type="sms", template_id=None):
    r = dclient.post(
        "/v1/campaigns",
        json={
            "name": f"{campaign_type} campaign",
            "campaign_type": campaign_type,
            **({"template_id": template_id} if template_id else {}),
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _activate(dclient, headers, campaign_id):
    return dclient.patch(
        f"/v1/campaigns/{campaign_id}/status", json={"status": "active"}, headers=headers
    )


class TestDltActivationGate:
    def test_sms_campaign_without_dlt_template_id_blocked(self, dclient, auth):
        headers, _ = auth
        template = _make_template(dclient, headers)  # no dlt_template_id
        campaign = _make_campaign(dclient, headers, template_id=template["id"])

        r = _activate(dclient, headers, campaign["id"])
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == "dlt_template_unregistered"
        # Hard block: status unchanged.
        c = dclient.get(f"/v1/campaigns/{campaign['id']}", headers=headers).json()
        assert c["status"] == "draft"

    def test_sms_campaign_without_any_template_blocked(self, dclient, auth):
        headers, _ = auth
        campaign = _make_campaign(dclient, headers)  # template_id None
        r = _activate(dclient, headers, campaign["id"])
        assert r.status_code == 422
        assert r.json()["detail"] == "dlt_template_unregistered"

    def test_sms_campaign_with_registered_template_activates(self, dclient, auth):
        headers, _ = auth
        template = _make_template(dclient, headers, dlt_template_id="1107123456789012345")
        campaign = _make_campaign(dclient, headers, template_id=template["id"])
        r = _activate(dclient, headers, campaign["id"])
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "active"

    def test_whatsapp_and_voice_campaigns_unaffected(self, dclient, auth):
        headers, _ = auth
        for campaign_type in ("whatsapp", "voice"):
            campaign = _make_campaign(dclient, headers, campaign_type=campaign_type)
            r = _activate(dclient, headers, campaign["id"])
            assert r.status_code == 200, (campaign_type, r.text)

    def test_whitespace_dlt_id_is_not_registered(self, dclient, auth):
        headers, _ = auth
        template = _make_template(dclient, headers, dlt_template_id="   ")
        campaign = _make_campaign(dclient, headers, template_id=template["id"])
        assert _activate(dclient, headers, campaign["id"]).status_code == 422


class TestDltMetadataFields:
    def test_template_editor_can_set_and_clear_dlt_fields(self, dclient, auth):
        headers, _ = auth
        template = _make_template(
            dclient, headers, dlt_template_id="1107000000000000001", dlt_header="KNNEXA"
        )
        assert template["dlt_template_id"] == "1107000000000000001"
        assert template["dlt_header"] == "KNNEXA"

        r = dclient.patch(
            f"/v1/templates/{template['id']}",
            json={"dlt_template_id": None, "dlt_header": None},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        # PATCH uses exclude_unset — explicit nulls must clear the fields.
        assert r.json()["dlt_template_id"] is None
        assert r.json()["dlt_header"] is None


def test_soft_deleted_template_is_not_registered(dclient, auth, db):
    # A deleted template must not satisfy the gate even if it carried a DLT id.
    from datetime import UTC, datetime

    from app.models.templates import Template

    headers, _ = auth
    template = _make_template(dclient, headers, dlt_template_id="1107123456789012345")
    campaign = _make_campaign(dclient, headers, template_id=template["id"])

    row = db.get(Template, __import__("uuid").UUID(template["id"]))
    row.deleted_at = datetime.now(UTC)
    db.commit()

    r = _activate(dclient, headers, campaign["id"])
    assert r.status_code == 422
    assert r.json()["detail"] == "dlt_template_unregistered"
