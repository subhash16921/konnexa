from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.core import keyvault
from app.services import twilio as twilio_svc
from app.services import twilio_provisioning
from app.services.twilio_provisioning import (
    run_provisioning,
    subaccount_secret_name,
)
from tests.conftest import TEST_ORG_ID


@pytest.fixture(autouse=True)
def clear_kv():
    """Reset the in-memory Key Vault fallback around each test."""
    keyvault._memory_store.clear()
    yield
    keyvault._memory_store.clear()


def _fake_master(sid: str = "ACfake123", token: str = "tok_secret") -> MagicMock:
    account = MagicMock()
    account.sid = sid
    account.auth_token = token
    client = MagicMock()
    client.api.v2010.accounts.list.return_value = []  # no existing -> create path
    client.api.v2010.accounts.create.return_value = account
    return client


def _fake_master_with_existing(sid: str = "ACexist", token: str = "reused_tok") -> MagicMock:
    existing = MagicMock()
    existing.sid = sid
    fetched = MagicMock()
    fetched.sid = sid
    fetched.auth_token = token
    client = MagicMock()
    client.api.v2010.accounts.list.return_value = [existing]
    client.api.v2010.accounts.return_value.fetch.return_value = fetched
    return client


def test_run_provisioning_success(db, org, monkeypatch):
    monkeypatch.setattr(twilio_provisioning.twilio_svc, "master_client", lambda: _fake_master())

    run_provisioning(str(TEST_ORG_ID), session=db)

    db.refresh(org)
    assert org.twilio_subaccount_sid == "ACfake123"
    assert org.twilio_status == "active"
    # Auth token persisted to Key Vault, never to the DB
    assert keyvault.get_secret(subaccount_secret_name("ACfake123")) == "tok_secret"


def test_run_provisioning_reuses_existing_subaccount(db, org, monkeypatch):
    """Idempotency: an orphaned subaccount (same friendly name) is adopted, not duplicated."""
    client = _fake_master_with_existing()
    monkeypatch.setattr(twilio_provisioning.twilio_svc, "master_client", lambda: client)

    run_provisioning(str(TEST_ORG_ID), session=db)

    client.api.v2010.accounts.create.assert_not_called()  # never created a duplicate
    db.refresh(org)
    assert org.twilio_subaccount_sid == "ACexist"
    assert org.twilio_status == "active"
    assert keyvault.get_secret(subaccount_secret_name("ACexist")) == "reused_tok"


def test_run_provisioning_failure_marks_failed(db, org, monkeypatch):
    def boom():
        raise RuntimeError("twilio is down")

    monkeypatch.setattr(twilio_provisioning.twilio_svc, "master_client", boom)

    run_provisioning(str(TEST_ORG_ID), session=db)

    db.refresh(org)
    assert org.twilio_status == "failed"
    assert org.twilio_subaccount_sid is None


def test_run_provisioning_is_idempotent(db, org, monkeypatch):
    org.twilio_subaccount_sid = "ACexisting"
    org.twilio_status = "active"
    db.commit()

    called = {"v": False}

    def _mc():
        called["v"] = True
        return _fake_master()

    monkeypatch.setattr(twilio_provisioning.twilio_svc, "master_client", _mc)

    run_provisioning(str(TEST_ORG_ID), session=db)

    assert called["v"] is False  # never touched Twilio for an already-provisioned org
    db.refresh(org)
    assert org.twilio_subaccount_sid == "ACexisting"


def test_client_for_org_uses_kv_token():
    keyvault.set_secret(subaccount_secret_name("ACxyz"), "subtoken")

    client = twilio_svc.client_for_org("ACxyz")

    assert client.username == "ACxyz"
    assert client.password == "subtoken"


def test_client_for_org_missing_token_raises():
    with pytest.raises(RuntimeError, match="No auth token"):
        twilio_svc.client_for_org("ACnotinkv")
