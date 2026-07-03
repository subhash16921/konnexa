"""
Dialler retry worker.

Consumes scheduled 'dialler_retry' messages from Azure Service Bus.
When a message is received (its scheduled delivery time has arrived), it
pushes the recipient back into the campaign's Redis dial queue.

Run with:
    python -m app.workers.dialler_retry_worker

Messages are produced by schedule_dialler_retry() in app/workers/service_bus.py.
In dev (no Service Bus configured), retries are pushed to Redis immediately
and this worker is not needed.
"""

from __future__ import annotations

import json
import logging
import signal
import sys
import uuid

from azure.servicebus import ServiceBusClient

from app.core.config import settings
from app.core.redis import get_redis
from app.db.session import SessionLocal, reset_rls_org_id, set_rls_org_id
from app.models.templates import Campaign, CampaignRecipient
from app.services.dialler import QUEUE_KEY

log = logging.getLogger(__name__)

# Maximum messages to prefetch from Service Bus
MAX_WAIT_TIME_SECONDS = 30


def _handle_retry_message(raw: str) -> bool:
    """
    Process a single retry message. Returns True on success, False to abandon.
    """
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        log.error("Could not parse retry message: %r", raw)
        return False

    msg_type = payload.get("type")
    if msg_type != "dialler_retry":
        log.warning("Unknown message type %r — ignoring", msg_type)
        return True  # complete so it doesn't block the queue

    try:
        campaign_id = uuid.UUID(payload["campaign_id"])
        recipient_id = uuid.UUID(payload["recipient_id"])
        org_id = uuid.UUID(payload["org_id"])
    except (KeyError, ValueError) as exc:
        log.error("Malformed retry message %r: %s", payload, exc)
        return False

    r = get_redis()

    rls_token = set_rls_org_id(str(org_id))
    with SessionLocal() as db:
        recipient = db.get(CampaignRecipient, recipient_id)
        if not recipient:
            log.warning("Retry: recipient %s not found — skipping", recipient_id)
            return True

        if recipient.organization_id != org_id:
            log.warning("Retry: org mismatch for recipient %s", recipient_id)
            return False

        if recipient.is_dnc:
            log.info("Retry: recipient %s is on DNC — not re-queuing", recipient_id)
            return True

        if recipient.status not in ("pending", "exhausted"):
            # Already dialled again or completed — skip
            log.info(
                "Retry: recipient %s has status %r — not re-queuing", recipient_id, recipient.status
            )
            return True

        campaign = db.get(Campaign, campaign_id)
        if not campaign or campaign.status not in ("active", "paused"):
            log.info("Retry: campaign %s is not active — not re-queuing", campaign_id)
            return True

        # Reset daily_attempt_count at midnight; for simplicity we just allow the retry
        recipient.status = "pending"
        db.commit()

    reset_rls_org_id(rls_token)

    # Push to the front of the queue (LPUSH = higher priority than newly loaded contacts)
    r.lpush(QUEUE_KEY.format(campaign_id), str(recipient_id))
    log.info("Re-queued recipient %s for campaign %s", recipient_id, campaign_id)
    return True


def _sb_client() -> ServiceBusClient:
    if settings.azure_service_bus_namespace:
        from azure.identity import DefaultAzureCredential

        return ServiceBusClient(
            fully_qualified_namespace=settings.azure_service_bus_namespace,
            credential=DefaultAzureCredential(),
        )
    raise RuntimeError(
        "AZURE_SERVICE_BUS_NAMESPACE is not configured. "
        "In dev mode, retries are pushed to Redis immediately — this worker is not needed."
    )


def run() -> None:
    if not settings.azure_service_bus_namespace:
        log.error(
            "AZURE_SERVICE_BUS_NAMESPACE is not configured. "
            "In dev mode, retries are pushed to Redis immediately — this worker is not needed."
        )
        sys.exit(1)

    log.info("Dialler retry worker starting…")

    stop = False

    def _shutdown(sig, frame):  # noqa: ANN001
        nonlocal stop
        log.info("Dialler retry worker shutting down (signal %s)", sig)
        stop = True

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    with _sb_client() as client:
        receiver = client.get_queue_receiver(
            queue_name=settings.azure_service_bus_dialler_queue,
            max_wait_time=MAX_WAIT_TIME_SECONDS,
        )
        with receiver:
            log.info("Listening on queue: %s", settings.azure_service_bus_dialler_queue)
            while not stop:
                messages = receiver.receive_messages(
                    max_message_count=10, max_wait_time=MAX_WAIT_TIME_SECONDS
                )
                for msg in messages:
                    if stop:
                        receiver.abandon_message(msg)
                        continue
                    try:
                        body = "".join(str(chunk) for chunk in msg.body)
                        success = _handle_retry_message(body)
                        if success:
                            receiver.complete_message(msg)
                        else:
                            receiver.dead_letter_message(
                                msg, reason="ProcessingFailed", error_description="See worker logs"
                            )
                    except Exception:
                        log.exception("Unexpected error processing retry message")
                        receiver.abandon_message(msg)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    run()
