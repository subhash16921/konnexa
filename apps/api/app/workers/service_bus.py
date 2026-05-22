from __future__ import annotations

import json

from azure.servicebus import ServiceBusClient, ServiceBusMessage

from app.core.config import settings


def enqueue_workflow(payload: dict) -> None:
    if not settings.azure_service_bus_connection_string:
        raise RuntimeError("AZURE_SERVICE_BUS_CONNECTION_STRING is not configured")

    with ServiceBusClient.from_connection_string(
        settings.azure_service_bus_connection_string
    ) as client:
        sender = client.get_queue_sender(queue_name=settings.azure_service_bus_workflow_queue)
        with sender:
            sender.send_messages(ServiceBusMessage(json.dumps(payload)))

