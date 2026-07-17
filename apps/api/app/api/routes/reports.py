from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.permissions import require_min_role
from app.db.session import get_db
from app.models.calls import Call
from app.models.crm import Contact, ContactChannel, Task
from app.models.identity import Membership, User
from app.models.messaging import Conversation, Message
from app.services.call_visibility import (
    calls_scope_clause,
    own_calls_clause,
    sees_org_wide_calls,
    team_user_ids,
)

router = APIRouter(prefix="/reports", tags=["reports"])


class DayCount(BaseModel):
    date: str
    count: int


class ReportsSummary(BaseModel):
    period_days: int
    # "personal" for agent/viewer (their own numbers), "org" for supervisor+ —
    # lets the UI label the page honestly instead of implying org-wide data.
    scope: str = "org"
    # Conversation volume
    total_conversations: int
    conversations_open: int
    conversations_resolved: int
    conversations_by_day: list[DayCount]
    # Call stats
    total_calls: int
    calls_completed: int
    calls_missed: int
    calls_inbound: int
    calls_outbound: int
    # Task stats
    tasks_open: int
    tasks_completed: int
    tasks_high_priority: int
    # Message volume
    messages_sent: int
    messages_received: int


@router.get("/summary", response_model=ReportsSummary)
def get_summary(
    days: int = 30,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    team_id: uuid.UUID | None = None,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportsSummary:
    user, membership = current
    organization_id = membership.organization_id
    # Custom range (from_date/to_date) overrides the day preset; else last N
    # days (clamped to a year). `until` bounds the top of the window so a real
    # historical range works, not just "last N".
    now = datetime.now(UTC)
    if from_date or to_date:
        since = from_date or (now - timedelta(days=max(1, min(days, 365))))
        until = to_date or now
        span_days = max(1, (until.date() - since.date()).days + 1)
    else:
        span_days = max(1, min(days, 365))
        since = now - timedelta(days=span_days)
        until = now

    # Agents/viewers get THEIR stats, not the org's (same rule as the call
    # log): assigned conversations/tasks, own calls, own/assigned messages.
    # Team supervisors get their TEAM's stats; org-wide viewers may filter to
    # one team with ?team_id= (a filter, so unattributed rows are excluded —
    # they belong to no team).
    personal = not sees_org_wide_calls(membership)
    auto_team = team_user_ids(db, membership)
    filter_team: set | None = None
    if team_id is not None and not personal and auto_team is None:
        filter_team = set(
            db.scalars(
                select(Membership.user_id).where(
                    Membership.organization_id == organization_id,
                    Membership.team_id == team_id,
                )
            )
        )
    scope = "personal" if personal else "team" if auto_team is not None else "org"

    conv_scope: list = []
    task_scope: list = []
    call_scope: list = []
    msg_scope: list = []
    if personal:
        conv_scope = [Conversation.assigned_to_user_id == user.id]
        task_scope = [Task.assigned_to_user_id == user.id]
        call_scope = [own_calls_clause(user)]
        my_conversations = select(Conversation.id).where(
            Conversation.organization_id == organization_id,
            Conversation.assigned_to_user_id == user.id,
        )
        msg_scope = [
            or_(
                Message.sender_user_id == user.id,
                Message.conversation_id.in_(my_conversations),
            )
        ]
    elif auto_team is not None or filter_team is not None:
        ids = auto_team if auto_team is not None else filter_team
        conv_scope = [Conversation.assigned_to_user_id.in_(ids)]
        task_scope = [Task.assigned_to_user_id.in_(ids)]
        if auto_team is not None:
            # Visibility scoping: unattributed calls stay visible (doctrine).
            call_scope = [or_(Call.agent_user_id.in_(ids), Call.agent_user_id.is_(None))]
        else:
            call_scope = [Call.agent_user_id.in_(ids)]
        team_conversations = select(Conversation.id).where(
            Conversation.organization_id == organization_id,
            Conversation.assigned_to_user_id.in_(ids),
        )
        msg_scope = [
            or_(
                Message.sender_user_id.in_(ids),
                Message.conversation_id.in_(team_conversations),
            )
        ]

    # ── Conversations ──────────────────────────────────────────────────────────
    total_convos = (
        db.scalar(
            select(func.count()).where(
                Conversation.organization_id == organization_id,
                Conversation.created_at.between(since, until),
                *conv_scope,
            )
        )
        or 0
    )

    open_convos = (
        db.scalar(
            select(func.count()).where(
                Conversation.organization_id == organization_id,
                Conversation.status == "open",
                *conv_scope,
            )
        )
        or 0
    )

    resolved_convos = (
        db.scalar(
            select(func.count()).where(
                Conversation.organization_id == organization_id,
                Conversation.status == "resolved",
                *conv_scope,
            )
        )
        or 0
    )

    # Group by calendar date (cast to date in UTC)
    day_rows = db.execute(
        select(
            func.date(Conversation.created_at).label("d"),
            func.count().label("n"),
        )
        .where(
            Conversation.organization_id == organization_id,
            Conversation.created_at.between(since, until),
            *conv_scope,
        )
        .group_by(func.date(Conversation.created_at))
        .order_by(func.date(Conversation.created_at))
    ).all()

    # Fill in zeroes for days with no conversations
    day_map: dict[date, int] = {r.d: r.n for r in day_rows}
    conversations_by_day: list[DayCount] = []
    for i in range(span_days):
        d = (until - timedelta(days=span_days - 1 - i)).date()
        conversations_by_day.append(DayCount(date=str(d), count=day_map.get(d, 0)))

    # ── Calls ──────────────────────────────────────────────────────────────────
    total_calls = (
        db.scalar(
            select(func.count()).where(
                Call.organization_id == organization_id,
                Call.started_at.between(since, until),
                *call_scope,
            )
        )
        or 0
    )

    calls_completed = (
        db.scalar(
            select(func.count()).where(
                Call.organization_id == organization_id,
                Call.started_at.between(since, until),
                Call.status == "completed",
                *call_scope,
            )
        )
        or 0
    )

    calls_missed = (
        db.scalar(
            select(func.count()).where(
                Call.organization_id == organization_id,
                Call.started_at.between(since, until),
                Call.status.in_(["no-answer", "missed", "busy"]),
                *call_scope,
            )
        )
        or 0
    )

    calls_inbound = (
        db.scalar(
            select(func.count()).where(
                Call.organization_id == organization_id,
                Call.started_at.between(since, until),
                Call.direction == "inbound",
                *call_scope,
            )
        )
        or 0
    )

    calls_outbound = (
        db.scalar(
            select(func.count()).where(
                Call.organization_id == organization_id,
                Call.started_at.between(since, until),
                Call.direction == "outbound",
                *call_scope,
            )
        )
        or 0
    )

    # ── Tasks ──────────────────────────────────────────────────────────────────
    tasks_open = (
        db.scalar(
            select(func.count()).where(
                Task.organization_id == organization_id,
                Task.status.in_(["open", "in_progress"]),
                *task_scope,
            )
        )
        or 0
    )

    tasks_completed = (
        db.scalar(
            select(func.count()).where(
                Task.organization_id == organization_id,
                Task.status == "completed",
                Task.completed_at.between(since, until),
                *task_scope,
            )
        )
        or 0
    )

    tasks_high_priority = (
        db.scalar(
            select(func.count()).where(
                Task.organization_id == organization_id,
                Task.priority == "high",
                Task.status.in_(["open", "in_progress"]),
                *task_scope,
            )
        )
        or 0
    )

    # ── Messages ───────────────────────────────────────────────────────────────
    messages_sent = (
        db.scalar(
            select(func.count()).where(
                Message.organization_id == organization_id,
                Message.created_at.between(since, until),
                Message.direction == "outbound",
                *msg_scope,
            )
        )
        or 0
    )

    messages_received = (
        db.scalar(
            select(func.count()).where(
                Message.organization_id == organization_id,
                Message.created_at.between(since, until),
                Message.direction == "inbound",
                *msg_scope,
            )
        )
        or 0
    )

    return ReportsSummary(
        period_days=span_days,
        scope=scope,
        total_conversations=total_convos,
        conversations_open=open_convos,
        conversations_resolved=resolved_convos,
        conversations_by_day=conversations_by_day,
        total_calls=total_calls,
        calls_completed=calls_completed,
        calls_missed=calls_missed,
        calls_inbound=calls_inbound,
        calls_outbound=calls_outbound,
        tasks_open=tasks_open,
        tasks_completed=tasks_completed,
        tasks_high_priority=tasks_high_priority,
        messages_sent=messages_sent,
        messages_received=messages_received,
    )


@router.get("/calls.csv")
def export_calls_csv(
    days: int = 30,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Raw call log for the period as CSV — the dataset analysts ask for. Role
    scoped exactly like the call log (agents/viewers get their own calls)."""
    import csv
    import io

    user, membership = current
    now = datetime.now(UTC)
    until = to_date or now
    since = from_date or (now - timedelta(days=max(1, min(days, 365))))

    stmt = (
        select(Call)
        .where(
            Call.organization_id == membership.organization_id,
            Call.started_at.between(since, until),
        )
        .order_by(Call.started_at.desc().nullslast())
        .limit(50_000)
    )
    csv_scope = calls_scope_clause(db, user, membership)
    if csv_scope is not None:
        stmt = stmt.where(csv_scope)
    calls = list(db.scalars(stmt))

    # Resolve contact names by the customer-side number (same as the call log).
    numbers = {(c.from_number if c.direction == "inbound" else c.to_number) for c in calls}
    numbers.discard(None)
    name_map: dict[str, str] = {}
    if numbers:
        rows = db.execute(
            select(ContactChannel.channel_value, Contact.display_name)
            .join(Contact, Contact.id == ContactChannel.contact_id)
            .where(
                ContactChannel.organization_id == membership.organization_id,
                ContactChannel.channel_value.in_(numbers),
            )
        ).all()
        name_map = {cv: dn for cv, dn in rows}

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        ["Started", "Direction", "Status", "From", "To", "Contact", "Duration (s)", "Disposition"]
    )
    for c in calls:
        party = c.from_number if c.direction == "inbound" else c.to_number
        w.writerow(
            [
                c.started_at.isoformat() if c.started_at else "",
                c.direction,
                c.status,
                c.from_number or "",
                c.to_number or "",
                name_map.get(party, "") if party else "",
                c.duration_seconds if c.duration_seconds is not None else "",
                c.disposition or "",
            ]
        )
    stamp = now.strftime("%Y%m%d-%H%M")
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="konnexa-calls-{stamp}.csv"'},
    )


class AgentReportRow(BaseModel):
    user_id: str
    full_name: str
    calls_made: int
    call_minutes: int
    messages_sent: int
    conversations_resolved: int
    tasks_completed: int
    tasks_open: int


@router.get("/agents", response_model=list[AgentReportRow])
def get_agent_report(
    days: int = 30,
    team_id: uuid.UUID | None = None,
    # Team performance is a supervisor+ view — agents/viewers must not see
    # their peers' productivity numbers.
    auth: tuple = Depends(require_min_role("supervisor")),
    db: Session = Depends(get_db),
) -> list[AgentReportRow]:
    """Per-agent activity for the period — supervisor view (persona gap #3).

    Attribution: calls by agent_user_id, conversations by assigned_to_user_id
    at resolution time, tasks by assignee, messages by the conversation's
    assignee (messages carry no sender id yet — documented approximation).
    """
    _, membership = auth
    organization_id = membership.organization_id
    days = max(1, min(days, 365))
    since = datetime.now(UTC) - timedelta(days=days)

    members_stmt = (
        select(Membership.user_id, User.full_name)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.organization_id == organization_id,
            Membership.status.in_(("active", "inactive")),
        )
    )
    # A team supervisor sees only their team's rows; an org-wide viewer may
    # narrow to one team with ?team_id=.
    auto_team = team_user_ids(db, membership)
    if auto_team is not None:
        members_stmt = members_stmt.where(Membership.user_id.in_(auto_team))
    elif team_id is not None:
        members_stmt = members_stmt.where(Membership.team_id == team_id)
    members = db.execute(members_stmt).all()

    calls = dict(
        db.execute(
            select(Call.agent_user_id, func.count())
            .where(
                Call.organization_id == organization_id,
                Call.created_at >= since,
                Call.agent_user_id.isnot(None),
            )
            .group_by(Call.agent_user_id)
        ).all()
    )
    call_secs = dict(
        db.execute(
            select(Call.agent_user_id, func.coalesce(func.sum(Call.duration_seconds), 0))
            .where(
                Call.organization_id == organization_id,
                Call.created_at >= since,
                Call.agent_user_id.isnot(None),
            )
            .group_by(Call.agent_user_id)
        ).all()
    )
    resolved = dict(
        db.execute(
            select(Conversation.assigned_to_user_id, func.count())
            .where(
                Conversation.organization_id == organization_id,
                Conversation.status == "resolved",
                Conversation.updated_at >= since,
                Conversation.assigned_to_user_id.isnot(None),
            )
            .group_by(Conversation.assigned_to_user_id)
        ).all()
    )
    msgs = dict(
        db.execute(
            select(Conversation.assigned_to_user_id, func.count(Message.id))
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Message.organization_id == organization_id,
                Message.direction == "outbound",
                Message.created_at >= since,
                Conversation.assigned_to_user_id.isnot(None),
            )
            .group_by(Conversation.assigned_to_user_id)
        ).all()
    )
    tasks_done = dict(
        db.execute(
            select(Task.assigned_to_user_id, func.count())
            .where(
                Task.organization_id == organization_id,
                Task.status == "completed",
                Task.completed_at >= since,
                Task.assigned_to_user_id.isnot(None),
            )
            .group_by(Task.assigned_to_user_id)
        ).all()
    )
    tasks_open = dict(
        db.execute(
            select(Task.assigned_to_user_id, func.count())
            .where(
                Task.organization_id == organization_id,
                Task.status.in_(("open", "in_progress")),
                Task.assigned_to_user_id.isnot(None),
            )
            .group_by(Task.assigned_to_user_id)
        ).all()
    )

    rows = [
        AgentReportRow(
            user_id=str(uid),
            full_name=name,
            calls_made=calls.get(uid, 0),
            call_minutes=round((call_secs.get(uid, 0) or 0) / 60),
            messages_sent=msgs.get(uid, 0),
            conversations_resolved=resolved.get(uid, 0),
            tasks_completed=tasks_done.get(uid, 0),
            tasks_open=tasks_open.get(uid, 0),
        )
        for uid, name in members
    ]
    rows.sort(key=lambda r: (-r.calls_made, -r.messages_sent, r.full_name))
    return rows


# ── SLA breach report ────────────────────────────────────────────────────────


class SLAReport(BaseModel):
    scope: str
    # Considered = conversations created in-window (open, or resolved in-window).
    considered: int
    first_response_breached: int
    first_response_at_risk: int  # unanswered, still within target
    resolution_breached: int
    resolution_at_risk: int


@router.get("/sla", response_model=SLAReport)
def get_sla_report(
    days: int = 30,
    team_id: uuid.UUID | None = None,
    auth: tuple = Depends(require_min_role("supervisor")),
    db: Session = Depends(get_db),
) -> SLAReport:
    """SLA breach counts for the period — supervisor+. Team supervisors see
    their team's conversations; org-wide viewers may filter with ?team_id=."""
    from app.services.sla import evaluate, load_policies

    _, membership = auth
    organization_id = membership.organization_id
    days = max(1, min(days, 365))
    since = datetime.now(UTC) - timedelta(days=days)

    auto_team = team_user_ids(db, membership)
    scope = "team" if auto_team is not None else "org"
    ids = auto_team
    if ids is None and team_id is not None:
        ids = set(
            db.scalars(
                select(Membership.user_id).where(
                    Membership.organization_id == organization_id,
                    Membership.team_id == team_id,
                )
            )
        )

    stmt = select(Conversation).where(
        Conversation.organization_id == organization_id,
        Conversation.created_at >= since,
        Conversation.deleted_at.is_(None),
    )
    if ids is not None:
        stmt = stmt.where(Conversation.assigned_to_user_id.in_(ids))
    conversations = list(db.scalars(stmt))

    policies = load_policies(db, organization_id)
    now = datetime.now(UTC)
    fr_breach = fr_risk = res_breach = res_risk = 0
    for conv in conversations:
        st = evaluate(conv, policies.get(conv.priority), now)
        if st.first_response == "breached":
            fr_breach += 1
        elif st.first_response == "ok":
            fr_risk += 1
        if st.resolution == "breached":
            res_breach += 1
        elif st.resolution == "ok":
            res_risk += 1

    return SLAReport(
        scope=scope,
        considered=len(conversations),
        first_response_breached=fr_breach,
        first_response_at_risk=fr_risk,
        resolution_breached=res_breach,
        resolution_at_risk=res_risk,
    )
