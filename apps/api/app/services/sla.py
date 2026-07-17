"""SLA evaluation for conversations.

Targets are per-priority minutes (models.messaging.SLAPolicy). The clock starts
at conversation creation. For each dimension:

  first response — met if first_response_at <= due; breached if unanswered past
    due or answered late; still "ok" (counting down) if unanswered but within
    the window.
  resolution — met if resolved_at <= due; breached if unresolved past due or
    resolved late; "ok" if unresolved within the window.

A NULL target means that dimension has no SLA and is reported as "none".
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.messaging import Conversation, SLAPolicy


@dataclass
class SLAStatus:
    first_response: str  # "met" | "breached" | "ok" | "none"
    resolution: str
    first_response_due_at: datetime | None
    resolution_due_at: datetime | None


def load_policies(db: Session, organization_id) -> dict[str, SLAPolicy]:
    return {
        p.priority: p
        for p in db.scalars(select(SLAPolicy).where(SLAPolicy.organization_id == organization_id))
    }


def _evaluate(start: datetime, target_minutes: int | None, done_at: datetime | None, now: datetime):
    if target_minutes is None:
        return "none", None
    due = start + timedelta(minutes=target_minutes)
    if done_at is not None:
        return ("met" if done_at <= due else "breached"), due
    return ("breached" if now > due else "ok"), due


def evaluate(
    conversation: Conversation,
    policy: SLAPolicy | None,
    now: datetime | None = None,
) -> SLAStatus:
    now = now or datetime.now(UTC)
    start = conversation.created_at
    fr_target = policy.first_response_minutes if policy else None
    res_target = policy.resolution_minutes if policy else None
    # A resolved thread's resolution clock stops at resolved_at; if we never
    # recorded first_response but it's resolved, treat resolution as the answer.
    fr_state, fr_due = _evaluate(start, fr_target, conversation.first_response_at, now)
    res_state, res_due = _evaluate(start, res_target, conversation.resolved_at, now)
    return SLAStatus(
        first_response=fr_state,
        resolution=res_state,
        first_response_due_at=fr_due,
        resolution_due_at=res_due,
    )
