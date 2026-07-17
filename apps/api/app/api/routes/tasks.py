from __future__ import annotations

import uuid
from datetime import UTC, datetime

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.cache import cache_bust, cache_epoch, cache_get, cache_set
from app.core.permissions import require_min_role
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.crm import Contact, Task
from app.models.identity import Membership, User
from app.schemas.common import decode_cursor, encode_cursor
from app.schemas.tasks import TaskCreate, TaskRead, TaskStatusUpdate, TaskUpdate
from app.services.call_visibility import sees_org_wide_calls
from app.services.team_access import agents_claim_unassigned

router = APIRouter(prefix="/tasks", tags=["tasks"])

_CACHE_KEY = "cache:tasks:{}"


def _task_scope_clause(db: Session, user: User, membership: Membership):
    """Agent/viewer task visibility: my tasks, plus the unassigned pool when
    the org allows claiming (owner/admin setting). Supervisor+ → None (org-wide).
    Mirrors the personal stats in reports/dashboard so list and numbers agree."""
    if sees_org_wide_calls(membership):
        return None
    if agents_claim_unassigned(db, membership):
        return or_(Task.assigned_to_user_id == user.id, Task.assigned_to_user_id.is_(None))
    return Task.assigned_to_user_id == user.id


def _can_touch_task(db: Session, task: Task, user: User, membership: Membership) -> bool:
    if sees_org_wide_calls(membership):
        return True
    if task.assigned_to_user_id == user.id:
        return True
    return task.assigned_to_user_id is None and agents_claim_unassigned(db, membership)


@router.get("/{task_id}", response_model=TaskRead)
def get_task(
    task_id: uuid.UUID,
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Task:
    user, membership = current
    task = db.get(Task, task_id)
    if (
        not task
        or task.organization_id != membership.organization_id
        or not _can_touch_task(db, task, user, membership)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


_DEFAULT_LIMIT = 50


def _task_next_cursor(response: Response, rows: list, limit: int) -> None:
    """Emit X-Next-Cursor when a full page came back. Sort key mirrors the list
    ordering: (due_at ASC NULLS LAST, created_at DESC, id DESC). Accepts ORM Tasks
    or cached dicts."""
    if len(rows) < limit:
        return
    last = rows[-1]
    if isinstance(last, dict):
        due_at, created_at, row_id = last["due_at"], last["created_at"], last["id"]
    else:
        due_at, created_at, row_id = last.due_at, last.created_at, last.id
    response.headers["X-Next-Cursor"] = encode_cursor(due_at, created_at, row_id)


@router.get("", response_model=list[TaskRead])
def list_tasks(
    response: Response,
    task_status: str | None = Query(default=None, alias="status"),
    priority: str | None = Query(default=None),
    assigned_to: uuid.UUID | None = Query(default=None),
    after: str | None = Query(default=None, description="Pagination cursor from the previous page"),
    limit: int = Query(default=_DEFAULT_LIMIT, ge=1, le=200),
    current: tuple[User, Membership] = Depends(get_current_user),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
):
    user, membership = current
    organization_id = membership.organization_id
    scope = _task_scope_clause(db, user, membership)
    has_filters = any([task_status, priority, assigned_to])
    # Scoped responses must never share the org-wide cache key — an admin's
    # cached page would be served to an agent (and vice versa).
    use_cache = not has_filters and after is None and limit == _DEFAULT_LIMIT and scope is None
    if use_cache:
        # Epoch BEFORE reading the DB — see cache_epoch: a concurrent write's
        # bust must invalidate this read's later cache_set.
        read_epoch = cache_epoch(r, _CACHE_KEY.format(organization_id))
        cached = cache_get(r, _CACHE_KEY.format(organization_id))
        if cached is not None:
            _task_next_cursor(response, cached, limit)
            return cached

    stmt = (
        select(Task)
        .where(Task.organization_id == organization_id)
        .order_by(Task.due_at.asc().nullslast(), Task.created_at.desc(), Task.id.desc())
        .limit(limit)
    )
    if task_status:
        stmt = stmt.where(Task.status == task_status)
    if priority:
        stmt = stmt.where(Task.priority == priority)
    if assigned_to:
        stmt = stmt.where(Task.assigned_to_user_id == assigned_to)
    if scope is not None:
        stmt = stmt.where(scope)

    if after:
        try:
            du_val, ca_val, id_val = decode_cursor(after)
            cursor_ca = datetime.fromisoformat(ca_val).replace(tzinfo=UTC)
            cursor_id = uuid.UUID(id_val)
            if du_val is None:
                stmt = stmt.where(
                    and_(
                        Task.due_at.is_(None),
                        or_(
                            Task.created_at < cursor_ca,
                            and_(Task.created_at == cursor_ca, Task.id < cursor_id),
                        ),
                    )
                )
            else:
                cursor_du = datetime.fromisoformat(du_val).replace(tzinfo=UTC)
                stmt = stmt.where(
                    or_(
                        Task.due_at > cursor_du,
                        and_(Task.due_at == cursor_du, Task.created_at < cursor_ca),
                        and_(
                            Task.due_at == cursor_du,
                            Task.created_at == cursor_ca,
                            Task.id < cursor_id,
                        ),
                        Task.due_at.is_(None),
                    )
                )
        except Exception:
            pass

    tasks = list(db.scalars(stmt))
    # Resolve contact names server-side: the UI's contacts list is paginated,
    # so client-side lookup showed a bare UUID for any contact past page one.
    contact_ids = {t.contact_id for t in tasks if t.contact_id}
    if contact_ids:
        rows = db.execute(
            select(Contact.id, Contact.display_name).where(
                Contact.organization_id == organization_id,
                Contact.id.in_(contact_ids),
            )
        ).all()
        name_map = {cid: name for cid, name in rows}
        for t in tasks:
            t._contact_display_name = name_map.get(t.contact_id)
    if use_cache:
        cache_set(
            r,
            _CACHE_KEY.format(organization_id),
            [TaskRead.model_validate(t).model_dump(mode="json") for t in tasks],
            epoch=read_epoch,
        )
    _task_next_cursor(response, tasks, limit)
    return tasks


@router.post("", response_model=TaskRead, status_code=201)
def create_task(
    payload: TaskCreate,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Task:
    _user, membership = auth
    organization_id = membership.organization_id
    task = Task(organization_id=organization_id, **payload.model_dump())
    db.add(task)
    db.commit()
    db.refresh(task)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return task


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdate,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Task:
    user, membership = auth
    organization_id = membership.organization_id
    task = db.get(Task, task_id)
    if (
        not task
        or task.organization_id != organization_id
        or not _can_touch_task(db, task, user, membership)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    updates = payload.model_dump(exclude_unset=True)
    # Agents claim (unassigned → me) or release (me → unassigned); arbitrary
    # reassignment is a supervisor+ action (NeoDove/Freshdesk allocation norm).
    if "assigned_to_user_id" in updates and not sees_org_wide_calls(membership):
        new_assignee = updates["assigned_to_user_id"]
        if new_assignee not in (None, user.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Agents can only claim tasks for themselves or release them",
            )
    for field, value in updates.items():
        setattr(task, field, value)
    if "status" in updates:
        task.completed_at = datetime.now(UTC) if updates["status"] == "completed" else None
    db.commit()
    db.refresh(task)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return task


@router.patch("/{task_id}/status", response_model=TaskRead)
def update_task_status(
    task_id: uuid.UUID,
    payload: TaskStatusUpdate,
    auth: tuple[User, Membership] = Depends(require_min_role("agent")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Task:
    user, membership = auth
    organization_id = membership.organization_id
    task = db.get(Task, task_id)
    if (
        not task
        or task.organization_id != organization_id
        or not _can_touch_task(db, task, user, membership)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    task.status = payload.status
    task.completed_at = datetime.now(UTC) if payload.status == "completed" else None
    db.commit()
    db.refresh(task)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return task


@router.delete("/{task_id}", status_code=204)
def delete_task(
    task_id: uuid.UUID,
    # Hard delete is destructive — a management action (Freshdesk: agents
    # cannot delete at all); agents cancel their own tasks instead.
    auth: tuple[User, Membership] = Depends(require_min_role("supervisor")),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> None:
    _user, membership = auth
    organization_id = membership.organization_id
    task = db.get(Task, task_id)
    if not task or task.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    db.delete(task)
    db.commit()
    cache_bust(r, _CACHE_KEY.format(organization_id))
