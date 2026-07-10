"""Contacts CSV import endpoint (POST /v1/contacts/import) + merge semantics."""

from __future__ import annotations

import io

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.core.redis import get_redis
from app.db.session import get_db
from app.main import app
from app.models.templates import CampaignRecipient

REGISTER = {
    "org_name": "Import Org",
    "org_slug": "import-org",
    "full_name": "Admin",
    "email": "admin@import-org.com",
    "password": "supersecret123",
}


def _csv(content: str) -> dict:
    """Build a multipart file dict for TestClient."""
    return {"file": ("upload.csv", io.BytesIO(content.encode()), "text/csv")}


@pytest.fixture
def fake_redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def iclient(db, fake_redis):
    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_redis] = lambda: fake_redis
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def auth(iclient):
    r = iclient.post("/v1/auth/register", json=REGISTER)
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = iclient.get("/v1/auth/me", headers=headers).json()
    return headers, me["organization_id"]


def _import(iclient, headers, csv_text: str):
    return iclient.post("/v1/contacts/import", files=_csv(csv_text), headers=headers)


def _get_contacts(iclient, headers):
    return iclient.get("/v1/contacts", headers=headers).json()


class TestImportCreate:
    def test_unknown_columns_land_in_metadata(self, iclient, auth):
        headers, _ = auth
        r = _import(
            iclient,
            headers,
            "name,phone,renewal_date,last_insurance\nJane,+14155550100,2026-08-01,Acme Life\n",
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["imported"] == 1
        assert data["updated"] == 0

        [contact] = _get_contacts(iclient, headers)
        assert contact["display_name"] == "Jane"
        assert contact["metadata"]["renewal_date"] == "2026-08-01"
        assert contact["metadata"]["last_insurance"] == "Acme Life"

    def test_email_and_timezone_stored_in_metadata(self, iclient, auth):
        headers, _ = auth
        r = _import(
            iclient,
            headers,
            "name,phone,email,timezone\nJane,+14155550100,jane@x.com,Asia/Kolkata\n",
        )
        assert r.json()["imported"] == 1
        [contact] = _get_contacts(iclient, headers)
        assert contact["metadata"]["email"] == "jane@x.com"
        assert contact["metadata"]["timezone"] == "Asia/Kolkata"

    def test_whatsapp_only_row_creates_whatsapp_channel(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "name,whatsapp\nBob,+14155550111\n")
        assert r.json()["imported"] == 1
        [contact] = _get_contacts(iclient, headers)
        [channel] = contact["channels"]
        assert channel["channel_type"] == "whatsapp"
        assert channel["channel_value"] == "+14155550111"
        assert channel["is_primary"] is True

    def test_lifecycle_consent_source_applied_on_create(self, iclient, auth):
        headers, _ = auth
        _import(
            iclient,
            headers,
            "name,phone,stage,consent,source\nJane,+14155550100,Customer,opted in,referral\n",
        )
        [contact] = _get_contacts(iclient, headers)
        assert contact["lifecycle_stage"] == "customer"
        assert contact["consent_status"] == "opted_in"
        assert contact["source"] == "referral"

    def test_invalid_lifecycle_falls_back_to_lead(self, iclient, auth):
        headers, _ = auth
        _import(iclient, headers, "name,phone,stage\nJane,+14155550100,platinum\n")
        [contact] = _get_contacts(iclient, headers)
        assert contact["lifecycle_stage"] == "lead"

    def test_no_campaign_recipients_created(self, iclient, auth, db):
        headers, org_id = auth
        _import(iclient, headers, "name,phone\nJane,+14155550100\n")
        count = db.query(CampaignRecipient).filter_by(organization_id=org_id).count()
        assert count == 0


class TestImportSkips:
    def test_invalid_number_skipped_with_error(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "name,phone\nJane,not-a-number\nBob,+14155550101\n")
        data = r.json()
        assert data["imported"] == 1
        assert data["skipped_invalid_phone"] == 1
        assert data["errors"]

    def test_row_without_any_number_column_counts_invalid(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "name,phone\nJane,\nBob,+14155550101\n")
        data = r.json()
        assert data["imported"] == 1
        assert data["skipped_invalid_phone"] == 1

    def test_dnc_number_skipped(self, iclient, auth):
        headers, org_id = auth
        iclient.post(
            f"/v1/organizations/{org_id}/dnc",
            json={"phone": "+14155550100"},
            headers=headers,
        )
        r = _import(iclient, headers, "name,phone\nJane,+14155550100\n")
        data = r.json()
        assert data["imported"] == 0
        assert data["skipped_dnc"] == 1

    def test_batch_duplicates_skipped(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "name,phone\nJane,+14155550100\nJane Again,+14155550100\n")
        data = r.json()
        assert data["imported"] == 1
        assert data["skipped_duplicate"] == 1

    def test_malformed_file_returns_422(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "")
        assert r.status_code == 422


class TestImportMerge:
    def test_reimport_overwrites_metadata_keys(self, iclient, auth):
        headers, _ = auth
        _import(iclient, headers, "name,phone,renewal_date\nJane,+14155550100,2026-08-01\n")
        r = _import(
            iclient,
            headers,
            "name,phone,renewal_date,plan\nJane,+14155550100,2027-08-01,Gold\n",
        )
        data = r.json()
        assert data["imported"] == 0
        assert data["updated"] == 1

        contacts = _get_contacts(iclient, headers)
        assert len(contacts) == 1  # no duplicate contact
        assert contacts[0]["metadata"]["renewal_date"] == "2027-08-01"
        assert contacts[0]["metadata"]["plan"] == "Gold"

    def test_merge_never_touches_lifecycle_or_consent(self, iclient, auth):
        headers, _ = auth
        _import(iclient, headers, "name,phone,stage\nJane,+14155550100,customer\n")
        _import(
            iclient,
            headers,
            "name,phone,stage,consent\nJane,+14155550100,inactive,opted_out\n",
        )
        [contact] = _get_contacts(iclient, headers)
        assert contact["lifecycle_stage"] == "customer"
        assert contact["consent_status"] == "unknown"

    def test_merge_fills_blank_fields_only(self, iclient, auth):
        headers, _ = auth
        iclient.post(
            "/v1/contacts",
            json={"display_name": "Jane Smith", "phone_number": "+14155550100"},
            headers=headers,
        )
        _import(
            iclient,
            headers,
            "name,phone,source\nSomeone Else,+14155550100,csv\n",
        )
        [contact] = _get_contacts(iclient, headers)
        # Real display name is kept; blank source is filled.
        assert contact["display_name"] == "Jane Smith"
        assert contact["source"] == "csv"

    def test_merge_upgrades_placeholder_display_name(self, iclient, auth):
        headers, _ = auth
        _import(iclient, headers, "phone\n+14155550100\n")
        [contact] = _get_contacts(iclient, headers)
        assert contact["display_name"] == "+14155550100"

        _import(iclient, headers, "name,phone\nJane,+14155550100\n")
        [contact] = _get_contacts(iclient, headers)
        assert contact["display_name"] == "Jane"

    def test_merge_adds_missing_whatsapp_channel(self, iclient, auth):
        headers, _ = auth
        _import(iclient, headers, "name,phone\nJane,+14155550100\n")
        _import(iclient, headers, "name,phone,whatsapp\nJane,+14155550100,+14155550100\n")
        [contact] = _get_contacts(iclient, headers)
        types = sorted(ch["channel_type"] for ch in contact["channels"])
        assert types == ["voice", "whatsapp"]
        # Existing primary is untouched.
        primary = [ch for ch in contact["channels"] if ch["is_primary"]]
        assert [ch["channel_type"] for ch in primary] == ["voice"]


class TestImportHardening:
    def test_ragged_row_does_not_crash(self, iclient, auth):
        headers, _ = auth
        # Trailing extra cell → csv.DictReader stores it under restkey None
        r = _import(iclient, headers, "name,phone\nJane,+14155550100,STRAY\n")
        assert r.status_code == 200, r.text
        assert r.json()["imported"] == 1

    def test_archived_contact_number_is_not_resurrected(self, iclient, auth):
        headers, _ = auth
        created = iclient.post(
            "/v1/contacts",
            json={"display_name": "Jane", "phone_number": "+14155550100"},
            headers=headers,
        ).json()
        iclient.delete(f"/v1/contacts/{created['id']}", headers=headers)

        r = _import(iclient, headers, "name,phone\nJane Again,+14155550100\n")
        data = r.json()
        assert data["imported"] == 0
        assert data["skipped_duplicate"] == 1
        assert any("archived" in e for e in data["errors"])
        # The archived contact stays invisible — nothing was merged into it.
        assert _get_contacts(iclient, headers) == []

    def test_noop_reimport_counts_unchanged_not_updated(self, iclient, auth):
        headers, _ = auth
        csv_text = "name,phone,renewal_date\nJane,+14155550100,2026-08-01\n"
        _import(iclient, headers, csv_text)
        data = _import(iclient, headers, csv_text).json()
        assert data["updated"] == 0
        assert data["unchanged"] == 1

    def test_reserved_ctwa_column_is_dropped(self, iclient, auth):
        headers, _ = auth
        _import(iclient, headers, "name,phone,ctwa\nJane,+14155550100,evil\n")
        [contact] = _get_contacts(iclient, headers)
        assert "ctwa" not in contact["metadata"]

    def test_empty_phone_cell_does_not_shadow_mobile(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "name,phone,mobile\nJane,,+14155550100\n")
        assert r.json()["imported"] == 1
        [contact] = _get_contacts(iclient, headers)
        assert contact["channels"][0]["channel_value"] == "+14155550100"

    def test_overlong_name_truncated_not_500(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, f"name,phone\n{'x' * 300},+14155550100\n")
        assert r.status_code == 200
        assert r.json()["imported"] == 1
        [contact] = _get_contacts(iclient, headers)
        assert len(contact["display_name"]) == 180

    def test_errors_carry_row_numbers(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "name,phone\nJane,not-a-number\n")
        assert r.json()["errors"][0].startswith("Row 2:")

    def test_unknown_stage_warns_in_errors(self, iclient, auth):
        headers, _ = auth
        r = _import(iclient, headers, "name,phone,stage\nJane,+14155550100,platinum\n")
        data = r.json()
        assert data["imported"] == 1
        assert any("Unknown lifecycle stage" in e for e in data["errors"])

    def test_oversized_file_rejected_413(self, iclient, auth):
        headers, _ = auth
        big = "name,phone\n" + ("Jane,+14155550100\n" * 400_000)  # > 5 MB
        r = _import(iclient, headers, big)
        assert r.status_code == 413

    def test_too_many_rows_rejected_422(self, iclient, auth):
        headers, _ = auth
        many = "name,phone\n" + "".join(f"J{i},+1415555{i:04d}\n" for i in range(10_001))
        r = _import(iclient, headers, many)
        assert r.status_code == 422
