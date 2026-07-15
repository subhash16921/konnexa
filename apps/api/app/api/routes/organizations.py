from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.permissions import require_role
from app.db.session import get_db
from app.models.identity import Organization
from app.schemas.auth import OrgMeRead, OrgUpdate
from app.services.entitlements import effective_entitlements

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _my_org_or_404(db: Session, org_id) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return org


def _org_me(org: Organization, entitlements: dict[str, bool]) -> OrgMeRead:
    """Org payload + the effective entitlement map the web UI renders (AD-3)."""
    return OrgMeRead.model_validate(
        {
            **{f: getattr(org, f) for f in OrgMeRead.model_fields if f != "entitlements"},
            "entitlements": entitlements,
        }
    )


@router.get("/me", response_model=OrgMeRead)
def get_my_org(
    current: tuple = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrgMeRead:
    _, membership = current
    org = _my_org_or_404(db, membership.organization_id)
    return _org_me(org, effective_entitlements(db, org.id))


@router.patch("/me", response_model=OrgMeRead)
def update_my_org(
    payload: OrgUpdate,
    # Org-wide settings are owner/admin territory — before this guard, ANY
    # member (agent, viewer) could rename the org or rewrite auto-reply config.
    current: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> OrgMeRead:
    _, membership = current
    org = _my_org_or_404(db, membership.organization_id)
    # Read the map BEFORE committing: if the entitlement read fails we 500 with
    # nothing written, never "saved but errored" (the update can't change grants).
    entitlements = effective_entitlements(db, org.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(org, field, value)
    db.commit()
    db.refresh(org)
    return _org_me(org, entitlements)
