from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime

from azure.servicebus import ServiceBusClient, ServiceBusMessage

from app.core.config import settings

log = logging.getLogger(__name__)


def _sb_client() -> ServiceBusClient:
    """Service Bus client — prefer passwordless managed identity (namespace FQDN);
    fall back to the connection string during the transition."""
    if settings.azure_service_bus_namespace:
        from azure.identity import DefaultAzureCredential

        return ServiceBusClient(
            fully_qualified_namespace=settings.azure_service_bus_namespace,
            credential=DefaultAzureCredential(),
        )
    if settings.azure_service_bus_connection_string:
        return ServiceBusClient.from_connection_string(settings.azure_service_bus_connection_string)
    raise RuntimeError("Service Bus is not configured (no namespace FQDN or connection string)")


def enqueue_workflow(payload: dict) -> None:
    with _sb_client() as client:
        sender = client.get_queue_sender(queue_name=settings.azure_service_bus_workflow_queue)
        with sender:
            sender.send_messages(ServiceBusMessage(json.dumps(payload)))


def schedule_dialler_retry(
    *,
    campaign_id: uuid.UUID,
    recipient_id: uuid.UUID,
    org_id: uuid.UUID,
    enqueue_at: datetime,
) -> None:
    """
    Schedule a dialler retry message to be delivered at enqueue_at.

    In production: sends a scheduled message to the dialler retries queue.
    In dev (no Service Bus): immediately pushes recipient to the Redis queue
    (delay is ignored — useful for local testing without Azure).
    """
    if (
        not settings.azure_service_bus_namespace
        and not settings.azure_service_bus_connection_string
    ):
        log.info(
            "Service Bus not configured — pushing dialler retry for %s immediately (dev mode)",
            recipient_id,
        )
        from app.core.redis import get_redis
        from app.services.dialler import QUEUE_KEY

        r = get_redis()
        r.rpush(QUEUE_KEY.format(campaign_id), str(recipient_id))
        return

    payload = {
        "type": "dialler_retry",
        "campaign_id": str(campaign_id),
        "recipient_id": str(recipient_id),
        "org_id": str(org_id),
    }

    # Azure Service Bus requires naive UTC datetime for scheduled_enqueue_time_utc
    enqueue_utc = enqueue_at.astimezone(UTC).replace(tzinfo=None)

    with _sb_client() as client:
        sender = client.get_queue_sender(queue_name=settings.azure_service_bus_dialler_queue)
        with sender:
            msg = ServiceBusMessage(json.dumps(payload))
            msg.scheduled_enqueue_time_utc = enqueue_utc
            sender.send_messages(msg)

    log.info(
        "Scheduled dialler retry for recipient %s at %s",
        recipient_id,
        enqueue_utc.isoformat(),
    )
