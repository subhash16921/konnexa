from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Task
from app.models.identity import Organization
from app.models.messaging import Conversation, Message

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class DashboardStats(BaseModel):
    open_conversations: int
    tasks_due_today: int
    calls_today: int
    messages_today: int


def org_day_bounds(tz_name: str | None, now: datetime | None = None) -> tuple[datetime, datetime]:
    """[start, end) of "today" in the org's local timezone, as aware datetimes.

    "Today" on the dashboard must mean the customer's day, not the server's —
    UTC midnight is 05:30 IST, which put early-morning activity in "yesterday".
    Unknown/invalid timezone names fall back to UTC rather than erroring.
    """
    try:
        tz = ZoneInfo(tz_name) if tz_name else UTC
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        tz = UTC
    local_now = (now or datetime.now(UTC)).astimezone(tz)
    start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


@router.get("/stats", response_model=DashboardStats)
def get_stats(
    organization_id=Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> DashboardStats:
    org = db.get(Organization, organization_id)
    today_start, today_end = org_day_bounds(org.timezone if org else None)

    open_convos = (
        db.scalar(
            select(func.count()).where(
                Conversation.organization_id == organization_id,
                Conversation.status == "open",
            )
        )
        or 0
    )

    tasks_due = (
        db.scalar(
            select(func.count()).where(
                Task.organization_id == organization_id,
                Task.status.in_(("open", "in_progress")),
                Task.due_at >= today_start,
                Task.due_at < today_end,
            )
        )
        or 0
    )

    calls_today = (
        db.scalar(
            select(func.count()).where(
                Call.organization_id == organization_id,
                Call.started_at >= today_start,
                Call.started_at < today_end,
            )
        )
        or 0
    )

    messages_today = (
        db.scalar(
            select(func.count()).where(
                Message.organization_id == organization_id,
                Message.created_at >= today_start,
                Message.created_at < today_end,
            )
        )
        or 0
    )

    return DashboardStats(
        open_conversations=open_convos,
        tasks_due_today=tasks_due,
        calls_today=calls_today,
        messages_today=messages_today,
    )
