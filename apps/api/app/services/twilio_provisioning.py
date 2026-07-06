"""Per-org Twilio subaccount provisioning.

Each Konnexa Organization gets its own Twilio subaccount (multi-tenancy). This
module creates the subaccount under the master account and stores its auth_token
in Key Vault. Only the subaccount SID is ever returned to the caller for
persistence in the database — the token never touches the DB.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core import keyvault
from app.core.config import settings
from app.services import twilio as twilio_svc

log = logging.getLogger(__name__)


class TwilioProvisioningError(RuntimeError):
    """Raised when a subaccount could not be provisioned."""


def subaccount_secret_name(subaccount_sid: str) -> str:
    """Key Vault secret name holding a subaccount's auth token.

    Key Vault names allow only alphanumerics and dashes; Twilio SIDs (AC...) are
    alphanumeric, so this is always valid.
    """
    return f"twilio-subaccount-{subaccount_sid}"


@dataclass(frozen=True)
class ProvisionResult:
    subaccount_sid: str
    friendly_name: str


def provision_org_subaccount(*, org_id: str) -> ProvisionResult:
    """Create a Twilio subaccount for an org and stash its token in Key Vault.

    Returns the SID for the caller to persist. Raises TwilioProvisioningError on
    any failure (the caller decides whether that should fail the surrounding
    operation — registration treats it as non-fatal).
    """
    # org_id (a UUID) is unique and deterministic; keep the name short — Twilio
    # caps friendlyName at 64 chars (the list filter rejects anything longer).
    friendly_name = f"konnexa-{org_id}"
    try:
        master = twilio_svc.master_client()
        # Idempotency: a prior attempt may have created the subaccount on Twilio
        # but failed before storing its token (orphan). The friendly name is
        # deterministic per org, so reuse an existing one instead of creating a
        # duplicate (which on a real account multiplies subaccounts, and on a
        # trial hits the subaccount cap). fetch() is needed because list() does
        # not populate auth_token.
        existing = master.api.v2010.accounts.list(friendly_name=friendly_name, limit=1)
        if existing:
            account = master.api.v2010.accounts(existing[0].sid).fetch()
            log.info("Reusing existing Twilio subaccount %s for org %s", account.sid, org_id)
        else:
            account = master.api.v2010.accounts.create(friendly_name=friendly_name)
    except Exception as exc:  # noqa: BLE001 — surface any provider/SDK error uniformly
        raise TwilioProvisioningError(
            f"Failed to provision Twilio subaccount for org {org_id}: {exc}"
        ) from exc

    keyvault.set_secret(subaccount_secret_name(account.sid), account.auth_token)
    log.info("Provisioned Twilio subaccount %s for org %s", account.sid, org_id)
    return ProvisionResult(subaccount_sid=account.sid, friendly_name=friendly_name)


def is_configured() -> bool:
    """True when master Twilio credentials are available to provision with."""
    return bool(settings.twilio_account_sid and settings.twilio_auth_token)


def run_provisioning(org_id: str, *, session: Session | None = None) -> None:
    """Provision an org's subaccount and update its row. Safe to retry.

    This is the single, self-contained unit of work — called today from a
    FastAPI background task, and trivially callable from a Service Bus worker
    later without change. It manages its own DB session unless one is passed
    (tests pass their session). Idempotent: a no-op once the org already has a
    subaccount SID.
    """
    import uuid

    from app.db.session import SessionLocal
    from app.models.identity import Organization

    oid = uuid.UUID(org_id) if isinstance(org_id, str) else org_id
    owns_session = session is None
    db = session or SessionLocal()
    try:
        org = db.get(Organization, oid)
        if org is None:
            log.warning("run_provisioning: org %s not found", org_id)
            return
        if org.twilio_subaccount_sid:
            log.info("run_provisioning: org %s already provisioned (%s)", org_id, org.twilio_status)
            return
        try:
            result = provision_org_subaccount(org_id=str(org.id))
            org.twilio_subaccount_sid = result.subaccount_sid
            org.twilio_status = "active"
            org.twilio_last_error = None
        except TwilioProvisioningError as exc:
            log.exception("run_provisioning: provisioning failed for org %s", org_id)
            org.twilio_status = "failed"
            # Surfaced in platform admin so ops can diagnose + retry from the UI.
            org.twilio_last_error = str(exc)[:500]
        db.commit()
    finally:
        if owns_session:
            db.close()
