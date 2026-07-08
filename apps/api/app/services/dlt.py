"""DLT compliance gating (Story 4.1, FR-12, AD-8).

Exactly one validator, called at the single campaign-activation boundary
(dialler.py status-change endpoint). Send paths are deliberately untouched:
a campaign that activated compliantly stays compliant, and scattering checks
across send paths is what AD-8 exists to prevent.
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.templates import Campaign, Template


def ensure_dlt_compliant(db: Session, campaign: Campaign) -> None:
    """Hard-block activating an SMS campaign without a DLT-registered template.

    Raises 422 `dlt_template_unregistered` (string-detail envelope, matching
    ensure_entitled's `entitlement_missing: ...` convention). WhatsApp and
    voice campaigns pass through untouched — DLT is an SMS-only regime.
    """
    if campaign.campaign_type != "sms":
        return

    template = db.get(Template, campaign.template_id) if campaign.template_id else None
    if (
        template is None
        or template.deleted_at is not None  # a deleted template is not a registered one
        or not (template.dlt_template_id or "").strip()
    ):
        raise HTTPException(status_code=422, detail="dlt_template_unregistered")
