"""Story 5.2 — seed content for new sales-team orgs (FR-15)."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.security import hash_platform_password
from app.models.crm import Tag
from app.models.dialler import DispositionCode
from app.models.identity import Organization, PlatformUser
from app.models.templates import Template
from app.services.seeds import seed_org_defaults

REGISTER = {
    "org_name": "Seeded Org",
    "org_slug": "seeded-org",
    "full_name": "Owner",
    "email": "owner@seeded-org.com",
    "password": "supersecret123",
}


def _org_id_by_slug(db, slug):
    return db.scalar(select(Organization.id).where(Organization.slug == slug))


def _counts(db, org_id):
    return {
        "templates": len(
            db.scalars(select(Template).where(Template.organization_id == org_id)).all()
        ),
        "dispositions": len(
            db.scalars(
                select(DispositionCode).where(DispositionCode.organization_id == org_id)
            ).all()
        ),
        "tags": len(db.scalars(select(Tag).where(Tag.organization_id == org_id)).all()),
    }


class TestSelfServeSeeding:
    def test_register_seeds_full_pack(self, client, db):
        r = client.post("/v1/auth/register", json=REGISTER)
        assert r.status_code == 201, r.text
        org_id = _org_id_by_slug(db, "seeded-org")
        db.expire_all()

        assert _counts(db, org_id) == {"templates": 11, "dispositions": 5, "tags": 3}

        templates = db.scalars(select(Template).where(Template.organization_id == org_id)).all()
        assert {t.kind for t in templates} == {"whatsapp", "sms", "canned"}
        # The four pack intents exist per channel.
        names = " ".join(t.name for t in templates).lower()
        for intent in ("intro", "follow-up", "confirmation", "re-engagement"):
            assert intent in names

        codes = {
            c.code: c
            for c in db.scalars(
                select(DispositionCode).where(DispositionCode.organization_id == org_id)
            )
        }
        assert set(codes) == {"interested", "callback", "not_interested", "wrong_number", "dnc"}
        assert codes["dnc"].triggers_dnc is True  # FR-15: DNC-flagged code triggers DNC
        assert codes["interested"].is_default is True
        assert codes["callback"].retry_after_min == 60

        tags = {t.name for t in db.scalars(select(Tag).where(Tag.organization_id == org_id))}
        assert tags == {"Hot lead", "Follow up", "Customer"}

    def test_seeding_is_idempotent(self, client, db):
        client.post("/v1/auth/register", json=REGISTER)
        org_id = _org_id_by_slug(db, "seeded-org")
        before = _counts(db, org_id)

        # Re-provisioning must never duplicate (AC).
        seed_org_defaults(db, org_id)
        db.commit()
        db.expire_all()
        assert _counts(db, org_id) == before

    def test_orgs_with_existing_content_are_not_overwritten(self, db, org):
        # An org that already owns content keeps it: category guards skip
        # templates/dispositions wholesale; tags only add missing pack names.
        db.add(
            Template(
                organization_id=org.id,
                name="My custom template",
                kind="whatsapp",
                channel_type="whatsapp",
                body="custom",
                variables={},
            )
        )
        db.add(DispositionCode(organization_id=org.id, code="won", label="Won", sort_order=1))
        db.commit()

        seed_org_defaults(db, org.id)
        db.commit()
        db.expire_all()

        templates = db.scalars(select(Template).where(Template.organization_id == org.id)).all()
        assert [t.name for t in templates] == ["My custom template"]  # untouched
        codes = db.scalars(
            select(DispositionCode).where(DispositionCode.organization_id == org.id)
        ).all()
        assert [c.code for c in codes] == ["won"]  # untouched

    def test_existing_orgs_not_retroactively_seeded(self, db, org):
        # The org fixture creates the org directly (no creation-path seeding);
        # nothing should have appeared as a side effect of other requests.
        assert _counts(db, org.id) == {"templates": 0, "dispositions": 0, "tags": 0}


class TestConsoleSeeding:
    def test_platform_created_org_is_seeded(self, client, db):
        admin = PlatformUser(
            email="padmin@example.com",
            full_name="P Admin",
            password_hash=hash_platform_password("platform-pass-123"),
            platform_role="platform_admin",
        )
        db.add(admin)
        db.commit()
        login = client.post(
            "/internal/platform/login",
            json={"email": "padmin@example.com", "password": "platform-pass-123"},
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        r = client.post(
            "/internal/platform/orgs",
            json={
                "org_name": "Console Org",
                "org_slug": f"console-org-{uuid.uuid4().hex[:6]}",
                "owner_email": "owner@console-org.com",
                "owner_full_name": "Console Owner",
                "seat_limit": 10,
            },
            headers=headers,
        )
        assert r.status_code == 201, r.text
        org_id = uuid.UUID(r.json()["org"]["id"])
        db.expire_all()
        assert _counts(db, org_id) == {"templates": 11, "dispositions": 5, "tags": 3}
