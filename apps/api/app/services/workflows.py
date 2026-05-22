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
    "new_inquiry_follow_up",
    "appointment_booking_status",
    "appointment_reminder",
    "no_show_follow_up",
    "treatment_follow_up",
    "six_month_recall_reminder",
    "bulk_template_campaign",
}


def workflow_queue_name(intent: WorkflowIntent) -> str:
    if intent.workflow_type not in V1_WORKFLOWS:
        raise ValueError(f"Unknown workflow type: {intent.workflow_type}")
    return intent.workflow_type.replace("_", "-")

