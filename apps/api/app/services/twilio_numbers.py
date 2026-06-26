"""Assign a phone number to an org and wire its inbound webhooks.

This is the glue between a provisioned subaccount and the existing inbound
routing in app.api.routes.webhooks: it creates the ChannelAccount rows that map
an inbound `To` number to an organization, and points the number's Twilio
SMS/Voice webhooks at this environment's API so inbound messages/calls arrive.

Buying brand-new numbers (search + purchase into a subaccount) is a separate,
upgrade-gated step; this module assigns a number the account already owns
(including the trial number on the master account).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.messaging import ChannelAccount
from app.services import twilio as twilio_svc

log = logging.getLogger(__name__)

# Channels an SMS/voice-capable number can serve. WhatsApp uses the same number
# but is provisioned separately via Twilio, so it is opt-in per assignment.
DEFAULT_CHANNELS = ("sms", "voice")


class NumberAssignmentError(RuntimeError):
    """Raised when a number could not be assigned."""


@dataclass(frozen=True)
class WebhookUrls:
    sms: str
    voice: str


def webhook_urls() -> WebhookUrls:
    """Public Twilio webhook URLs for this environment (from api_base_url)."""
    base = settings.api_base_url.rstrip("/")
    return WebhookUrls(
        sms=f"{base}/v1/webhooks/twilio",
        voice=f"{base}/v1/webhooks/twilio/voice",
    )


def _client_owning_number(org_subaccount_sid: str | None, phone_number: str):
    """Return a Twilio client for the account that owns the number.

    Real per-org numbers live in the org's subaccount; the trial number lives on
    the master account. Try the subaccount first, then fall back to master.
    """
    candidates = []
    if org_subaccount_sid:
        candidates.append(twilio_svc.client_for_org(org_subaccount_sid))
    candidates.append(twilio_svc.master_client())
    for client in candidates:
        if client.incoming_phone_numbers.list(phone_number=phone_number, limit=1):
            return client
    raise NumberAssignmentError(f"Number {phone_number} not found on any owned account")


def assign_number_to_org(
    db: Session,
    *,
    org,
    phone_number: str,
    channel_types: tuple[str, ...] = DEFAULT_CHANNELS,
) -> list[ChannelAccount]:
    """Point the number's webhooks at this env and create its ChannelAccount rows.

    Idempotent: re-running updates the same ChannelAccount per (org, channel_type)
    rather than creating duplicates.
    """
    urls = webhook_urls()
    try:
        client = _client_owning_number(org.twilio_subaccount_sid, phone_number)
        number = client.incoming_phone_numbers.list(phone_number=phone_number, limit=1)[0]
        number.update(
            sms_url=urls.sms,
            sms_method="POST",
            voice_url=urls.voice,
            voice_method="POST",
        )
    except NumberAssignmentError:
        raise
    except Exception as exc:  # noqa: BLE001 — surface SDK/provider errors uniformly
        raise NumberAssignmentError(
            f"Failed to configure webhooks for {phone_number}: {exc}"
        ) from exc

    accounts: list[ChannelAccount] = []
    for channel_type in channel_types:
        existing = db.scalar(
            select(ChannelAccount).where(
                ChannelAccount.organization_id == org.id,
                ChannelAccount.channel_type == channel_type,
                ChannelAccount.provider_account_id == phone_number,
            )
        )
        if existing:
            existing.status = "active"
            existing.twilio_subaccount_sid = org.twilio_subaccount_sid
            accounts.append(existing)
            continue
        account = ChannelAccount(
            organization_id=org.id,
            channel_type=channel_type,
            provider="twilio",
            provider_account_id=phone_number,
            twilio_subaccount_sid=org.twilio_subaccount_sid,
            display_name=phone_number,
            status="active",
        )
        db.add(account)
        accounts.append(account)

    db.commit()
    log.info("Assigned %s to org %s for channels %s", phone_number, org.id, list(channel_types))
    return accounts
