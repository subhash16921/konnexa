"""Org provisioning worker.

Consumes 'org_provision' messages from the konnexa-workflows Service Bus queue
and calls twilio_provisioning.run_provisioning for each org. Idempotent — safe
to retry (run_provisioning is a no-op once already provisioned).

Run with:
    python -m app.workers.provisioning_worker

In dev (no Service Bus configured), approve_org falls back to a FastAPI
BackgroundTask and this worker is not needed.
"""

from __future__ import annotations

import json
import logging
import signal
import sys
import uuid

from azure.servicebus import ServiceBusClient

from app.core.config import settings
from app.services import twilio_provisioning

log = logging.getLogger(__name__)

MAX_WAIT_TIME_SECONDS = 30


def _handle_provision_message(raw: str) -> bool:
    """Process a single org_provision message. Returns True on success, False to dead-letter."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        log.error("Could not parse provisioning message: %r", raw)
        return False

    msg_type = payload.get("type")
    if msg_type != "org_provision":
        log.warning("Unknown message type %r — ignoring", msg_type)
        return True  # complete so it doesn't block the queue

    raw_id = payload.get("org_id")
    if not raw_id:
        log.error("Missing org_id in provisioning message: %r", payload)
        return False

    try:
        uuid.UUID(raw_id)
    except ValueError:
        log.error("Invalid org_id %r — dead-lettering", raw_id)
        return False

    log.info("Provisioning Twilio subaccount for org %s", raw_id)
    twilio_provisioning.run_provisioning(raw_id)
    return True


def _sb_client() -> ServiceBusClient:
    if settings.azure_service_bus_namespace:
        from azure.identity import DefaultAzureCredential

        return ServiceBusClient(
            fully_qualified_namespace=settings.azure_service_bus_namespace,
            credential=DefaultAzureCredential(),
        )
    if settings.azure_service_bus_connection_string:
        return ServiceBusClient.from_connection_string(settings.azure_service_bus_connection_string)
    raise RuntimeError(
        "Service Bus is not configured. "
        "In dev mode, provisioning runs as a FastAPI background task — this worker is not needed."
    )


_NOT_CONFIGURED = (
    "Service Bus is not configured. "
    "In dev mode, provisioning runs as a FastAPI background task — this worker is not needed."
)


def _sb_configured() -> bool:
    return bool(
        settings.azure_service_bus_namespace or settings.azure_service_bus_connection_string
    )


def run() -> None:
    if not _sb_configured():
        log.error(_NOT_CONFIGURED)
        sys.exit(1)

    log.info("Provisioning worker starting…")

    stop = False

    def _shutdown(sig, frame):  # noqa: ANN001
        nonlocal stop
        log.info("Provisioning worker shutting down (signal %s)", sig)
        stop = True

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    with _sb_client() as client:
        receiver = client.get_queue_receiver(
            queue_name=settings.azure_service_bus_workflow_queue,
            max_wait_time=MAX_WAIT_TIME_SECONDS,
        )
        with receiver:
            log.info("Listening on queue: %s", settings.azure_service_bus_workflow_queue)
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
                        success = _handle_provision_message(body)
                        if success:
                            receiver.complete_message(msg)
                        else:
                            receiver.dead_letter_message(
                                msg,
                                reason="ProcessingFailed",
                                error_description="See worker logs",
                            )
                    except Exception:
                        log.exception("Unexpected error processing provisioning message")
                        receiver.abandon_message(msg)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    run()
