from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from twilio.base.exceptions import TwilioRestException

from app.models.calls import Call
from app.services import recording_retention

from .conftest import TEST_ORG_ID

SUB_SID = "AC" + "9" * 32


def _call(db, *, sid: str, age_days: int) -> Call:
    call = Call(
        organization_id=TEST_ORG_ID,
        direction="outbound",
        call_type="webrtc",
        status="completed",
        recording_sid=sid,
        recording_url=f"https://api.twilio.com/rec/{sid}",
        started_at=datetime.now(UTC) - timedelta(days=age_days),
    )
    db.add(call)
    db.flush()
    # created_at is server-defaulted to now — backdate it explicitly, it is
    # what the sweep filters on.
    call.created_at = datetime.now(UTC) - timedelta(days=age_days)
    db.commit()
    return call


def _org_with_subaccount(db, org):
    org.twilio_subaccount_sid = SUB_SID
    db.commit()


def test_purge_deletes_only_expired_recordings(db, org, monkeypatch):
    _org_with_subaccount(db, org)
    old = _call(db, sid="RE" + "1" * 32, age_days=400)
    fresh = _call(db, sid="RE" + "2" * 32, age_days=10)

    fake_client = MagicMock()
    monkeypatch.setattr(recording_retention.twilio_svc, "client_for_org", lambda sid: fake_client)

    purged = recording_retention.purge_expired_recordings()

    assert purged == 1
    fake_client.recordings.assert_called_once_with("RE" + "1" * 32)
    db.expire_all()
    assert db.get(Call, old.id).recording_sid is None
    assert db.get(Call, old.id).recording_url is None
    assert db.get(Call, fresh.id).recording_sid == "RE" + "2" * 32


def test_purge_treats_twilio_404_as_already_deleted(db, org, monkeypatch):
    _org_with_subaccount(db, org)
    old = _call(db, sid="RE" + "3" * 32, age_days=400)

    fake_client = MagicMock()
    fake_client.recordings.return_value.delete.side_effect = TwilioRestException(
        status=404, uri="/rec", msg="not found"
    )
    monkeypatch.setattr(recording_retention.twilio_svc, "client_for_org", lambda sid: fake_client)

    purged = recording_retention.purge_expired_recordings()

    assert purged == 1
    db.expire_all()
    assert db.get(Call, old.id).recording_sid is None


def test_purge_keeps_row_when_twilio_delete_fails(db, org, monkeypatch):
    _org_with_subaccount(db, org)
    old = _call(db, sid="RE" + "4" * 32, age_days=400)

    fake_client = MagicMock()
    fake_client.recordings.return_value.delete.side_effect = TwilioRestException(
        status=500, uri="/rec", msg="twilio down"
    )
    monkeypatch.setattr(recording_retention.twilio_svc, "client_for_org", lambda sid: fake_client)

    purged = recording_retention.purge_expired_recordings()

    # Not purged — fields stay so the next daily sweep retries.
    assert purged == 0
    db.expire_all()
    assert db.get(Call, old.id).recording_sid == "RE" + "4" * 32


def test_purge_skips_orgs_without_subaccount(db, org, monkeypatch):
    # org has no twilio_subaccount_sid → never enumerated, no Twilio client built.
    _call(db, sid="RE" + "5" * 32, age_days=400)

    def _boom(sid):  # pragma: no cover — must not be reached
        raise AssertionError("client_for_org should not be called")

    monkeypatch.setattr(recording_retention.twilio_svc, "client_for_org", _boom)
    assert recording_retention.purge_expired_recordings() == 0


def test_purge_isolates_org_failures(db, org, monkeypatch):
    # A tenant whose Twilio client can't even be built must not break the
    # sweep for other tenants (returns what it managed to purge).
    from app.models.identity import Organization

    _org_with_subaccount(db, org)
    _call(db, sid="RE" + "6" * 32, age_days=400)

    broken_org = Organization(
        id=uuid.uuid4(),
        name="Broken",
        slug=f"broken-{uuid.uuid4().hex[:6]}",
        twilio_subaccount_sid="AC" + "0" * 32,
    )
    db.add(broken_org)
    db.commit()

    fake_client = MagicMock()

    def _client_for_org(sid):
        if sid == "AC" + "0" * 32:
            raise RuntimeError("no auth token in Key Vault")
        return fake_client

    monkeypatch.setattr(recording_retention.twilio_svc, "client_for_org", _client_for_org)

    assert recording_retention.purge_expired_recordings() == 1


def test_per_org_retention_override(db, org, monkeypatch):
    # Org says 30 days; the 40-day-old recording goes even though the
    # platform default (365) would have kept it.
    org.twilio_subaccount_sid = SUB_SID
    org.recording_retention_days = 30
    db.commit()
    old = _call(db, sid="RE" + "7" * 32, age_days=40)

    fake_client = MagicMock()
    monkeypatch.setattr(recording_retention.twilio_svc, "client_for_org", lambda sid: fake_client)

    assert recording_retention.purge_expired_recordings() == 1
    db.expire_all()
    assert db.get(Call, old.id).recording_sid is None
