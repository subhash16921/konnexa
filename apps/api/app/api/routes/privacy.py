"""DPDP / data-subject-request console: export a contact's data, honour
right-to-erasure, and run retention purges. Owner/admin only — these are
compliance operations, and every one is audit-logged."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.audit_logs import write_audit_log
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.crm import Contact
from app.models.identity import Organization
from app.services import privacy

router = APIRouter(prefix="/privacy", tags=["privacy"])


def _contact_or_404(db: Session, contact_id: uuid.UUID, org_id: uuid.UUID) -> Contact:
    contact = db.scalar(
        select(Contact).where(Contact.id == contact_id, Contact.organization_id == org_id)
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return contact


@router.get("/contacts/{contact_id}/export")
def export_data_subject(
    contact_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> Response:
    """Data-subject access request: the full record we hold, as a JSON file."""
    user, membership = auth
    contact = _contact_or_404(db, contact_id, membership.organization_id)
    bundle = privacy.export_contact_data(db, contact)
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="privacy.dsr_export",
        target_type="contact",
        target_id=contact.id,
    )
    db.commit()
    return Response(
        json.dumps(bundle, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="dsr-{contact_id}.json"',
        },
    )


@router.post("/contacts/{contact_id}/erase", status_code=200)
def erase_data_subject(
    contact_id: uuid.UUID,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Right to erasure — irreversibly scrub this contact's PII. The row is
    kept as an anonymised tombstone (aggregate reporting + audit integrity
    survive); it can never be reactivated."""
    user, membership = auth
    contact = _contact_or_404(db, contact_id, membership.organization_id)
    if contact.erased_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Contact is already erased"
        )
    counts = privacy.erase_contact(db, contact)
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="privacy.contact_erased",
        target_type="contact",
        target_id=contact.id,
        payload=counts,  # counts only — never the erased PII itself
    )
    db.commit()
    return {"erased": True, "counts": counts}


@router.post("/retention/run", status_code=200)
def run_retention(
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict:
    """Apply the org's message-retention policy now (also runs on a schedule).
    Redacts message bodies older than message_retention_days."""
    _user, membership = auth
    org = db.get(Organization, membership.organization_id)
    if not org or not org.message_retention_days:
        return {"redacted": 0, "policy": None}
    redacted = privacy.purge_expired_messages(
        db, membership.organization_id, org.message_retention_days
    )
    db.commit()
    return {"redacted": redacted, "policy": org.message_retention_days}
