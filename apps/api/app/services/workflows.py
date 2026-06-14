from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class WorkflowIntent:
    organization_id: UUID
    contact_id: UUID
    workflow_type: str
    source_id: UUID | None = None


V1_WORKFLOWS = {
    "inbound_message_routing",
    "outbound_message_send",
    "inbound_call_handling",
    "outbound_call",
    "bulk_template_campaign",
    "missed_call_followup",
}


def workflow_queue_name(intent: WorkflowIntent) -> str:
    if intent.workflow_type not in V1_WORKFLOWS:
        raise ValueError(f"Unknown workflow type: {intent.workflow_type}")
    return intent.workflow_type.replace("_", "-")
