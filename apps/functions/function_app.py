"""Azure Functions entry point — background workers for Konnexa.

Triggers:
  handle_workflow      — Service Bus queue 'konnexa-workflows'
                         Handles: org_provision
  handle_dialler_retry — Service Bus queue 'konnexa-dialler-retries'
                         Handles: scheduled dialler retry messages
"""

from __future__ import annotations

import json
import logging

import azure.functions as func

app = func.FunctionApp()


@app.service_bus_queue_trigger(
    arg_name="msg",
    queue_name="%WORKFLOW_QUEUE_NAME%",
    connection="AzureServiceBus",
)
def handle_workflow(msg: func.ServiceBusMessage) -> None:
    """Consume messages from the konnexa-workflows queue."""
    body = msg.get_body().decode("utf-8")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        logging.error("Could not parse workflow message: %r", body)
        raise  # abandon → dead-letter after maxDeliveryCount

    msg_type = payload.get("type")

    if msg_type == "org_provision":
        org_id = payload.get("org_id")
        if not org_id:
            raise ValueError("org_provision message is missing org_id")
        logging.info("Provisioning Twilio subaccount for org %s", org_id)
        from app.services import twilio_provisioning  # noqa: PLC0415

        twilio_provisioning.run_provisioning(org_id)

    elif msg_type == "ai_call_notes":
        call_id = payload.get("call_id")
        org_id = payload.get("org_id")
        if not call_id or not org_id:
            raise ValueError("ai_call_notes message is missing call_id or org_id")
        logging.info("Running AI call-notes pipeline for call %s", call_id)
        from app.services import ai_notes  # noqa: PLC0415

        ai_notes.run_ai_notes_pipeline(call_id, org_id, payload.get("triggered_at"))

    else:
        # Unknown types: complete without action so they don't block the queue.
        logging.warning("Unknown workflow message type %r — completing without action", msg_type)


@app.service_bus_queue_trigger(
    arg_name="msg",
    queue_name="%DIALLER_QUEUE_NAME%",
    connection="AzureServiceBus",
)
def handle_dialler_retry(msg: func.ServiceBusMessage) -> None:
    """Consume scheduled retry messages from the konnexa-dialler-retries queue."""
    body = msg.get_body().decode("utf-8")

    from app.workers.dialler_retry_worker import _handle_retry_message  # noqa: PLC0415

    success = _handle_retry_message(body)
    if not success:
        raise RuntimeError("Dialler retry processing failed — abandoning for dead-letter")
