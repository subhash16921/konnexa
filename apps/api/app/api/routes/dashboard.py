from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Task
from app.models.identity import Membership, Organization, User
from app.models.messaging import Conversation, Message
from app.services.call_visibility import calls_scope_clause, sees_org_wide_calls, team_user_ids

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
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardStats:
    user, membership = current
    organization_id = membership.organization_id
    org = db.get(Organization, organization_id)
    today_start, today_end = org_day_bounds(org.timezone if org else None)
    # Agents/viewers get THEIR numbers, not the org's (same rule as the call
    # log): their assigned conversations/tasks, own calls, own messages.
    # Team supervisors get their TEAM's numbers (call scoping doctrine).
    personal = not sees_org_wide_calls(membership)
    team_ids = team_user_ids(db, membership)

    convo_stmt = select(func.count()).where(
        Conversation.organization_id == organization_id,
        Conversation.status == "open",
    )
    if personal:
        convo_stmt = convo_stmt.where(Conversation.assigned_to_user_id == user.id)
    elif team_ids is not None:
        convo_stmt = convo_stmt.where(Conversation.assigned_to_user_id.in_(team_ids))
    open_convos = db.scalar(convo_stmt) or 0

    tasks_stmt = select(func.count()).where(
        Task.organization_id == organization_id,
        Task.status.in_(("open", "in_progress")),
        Task.due_at >= today_start,
        Task.due_at < today_end,
    )
    if personal:
        tasks_stmt = tasks_stmt.where(Task.assigned_to_user_id == user.id)
    elif team_ids is not None:
        tasks_stmt = tasks_stmt.where(Task.assigned_to_user_id.in_(team_ids))
    tasks_due = db.scalar(tasks_stmt) or 0

    calls_stmt = select(func.count()).where(
        Call.organization_id == organization_id,
        Call.started_at >= today_start,
        Call.started_at < today_end,
    )
    call_scope = calls_scope_clause(db, user, membership)
    if call_scope is not None:
        calls_stmt = calls_stmt.where(call_scope)
    calls_today = db.scalar(calls_stmt) or 0

    msg_stmt = select(func.count()).where(
        Message.organization_id == organization_id,
        Message.created_at >= today_start,
        Message.created_at < today_end,
    )
    if personal:
        my_conversations = select(Conversation.id).where(
            Conversation.organization_id == organization_id,
            Conversation.assigned_to_user_id == user.id,
        )
        msg_stmt = msg_stmt.where(
            or_(
                Message.sender_user_id == user.id,
                Message.conversation_id.in_(my_conversations),
            )
        )
    elif team_ids is not None:
        team_conversations = select(Conversation.id).where(
            Conversation.organization_id == organization_id,
            Conversation.assigned_to_user_id.in_(team_ids),
        )
        msg_stmt = msg_stmt.where(
            or_(
                Message.sender_user_id.in_(team_ids),
                Message.conversation_id.in_(team_conversations),
            )
        )
    messages_today = db.scalar(msg_stmt) or 0

    return DashboardStats(
        open_conversations=open_convos,
        tasks_due_today=tasks_due,
        calls_today=calls_today,
        messages_today=messages_today,
    )
