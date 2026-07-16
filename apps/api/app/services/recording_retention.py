"""Recording retention sweep.

Call recordings live on Twilio, which keeps them forever by default. Policy
decision (Customer Zero, 2026-07-15): keep recordings for ONE YEAR, then
delete — long enough for QA and dispute review, defensible under DPDP.

Runs daily from the functions worker's timer trigger. Per org: delete the
Twilio recording for every call older than the retention window, then blank
the recording fields on the Call row (the AI note and transcript remain the
durable record).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from twilio.base.exceptions import TwilioRestException

from app.core.config import settings
from app.db.session import system_db_session
from app.models.calls import Call
from app.models.identity import Organization
from app.services import twilio as twilio_svc

log = logging.getLogger(__name__)


def purge_expired_recordings(retention_days: int | None = None) -> int:
    """Delete org recordings older than the retention window. Returns count purged.

    Per-org failures are logged and skipped — one org's Twilio hiccup must not
    stall every other tenant's sweep; the next daily run retries whatever is left.
    """
    purged = 0

    # organizations carries no org_id column and is not RLS-protected — a
    # system session can enumerate tenants; calls are then read per-org.
    with system_db_session() as db:
        org_rows = db.execute(
            select(
                Organization.id,
                Organization.twilio_subaccount_sid,
                Organization.recording_retention_days,
            ).where(Organization.twilio_subaccount_sid.isnot(None))
        ).all()

    now = datetime.now(UTC)
    for org_id, subaccount_sid, org_days in org_rows:
        # Per-org override beats the caller's override beats the platform default.
        days = org_days or retention_days or settings.recording_retention_days
        cutoff = now - timedelta(days=days)
        try:
            purged += _purge_org(org_id, subaccount_sid, cutoff)
        except Exception:  # noqa: BLE001 — isolate tenants from each other
            log.exception("Recording retention sweep failed for org %s", org_id)
    return purged


def _purge_org(org_id, subaccount_sid: str, cutoff: datetime) -> int:
    purged = 0
    with system_db_session(org_id) as db:
        calls = db.scalars(
            select(Call).where(
                Call.organization_id == org_id,
                Call.recording_sid.isnot(None),
                Call.created_at < cutoff,
            )
        ).all()
        if not calls:
            return 0

        client = twilio_svc.client_for_org(subaccount_sid)
        for call in calls:
            try:
                client.recordings(call.recording_sid).delete()
            except TwilioRestException as exc:
                if exc.status != 404:  # already gone on Twilio = success
                    log.warning(
                        "Could not delete recording %s (org %s): %s",
                        call.recording_sid,
                        org_id,
                        exc,
                    )
                    continue
            call.recording_sid = None
            call.recording_url = None
            purged += 1
        db.commit()
    return purged
