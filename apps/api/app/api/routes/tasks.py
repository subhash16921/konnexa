from __future__ import annotations

import uuid
from datetime import UTC, datetime

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_organization_id
from app.core.cache import cache_bust, cache_get, cache_set
from app.core.redis import get_redis
from app.db.session import get_db
from app.models.crm import Task
from app.schemas.tasks import TaskCreate, TaskRead, TaskStatusUpdate

router = APIRouter(prefix="/tasks", tags=["tasks"])

_CACHE_KEY = "cache:tasks:{}"


@router.get("/{task_id}", response_model=TaskRead)
def get_task(
    task_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
) -> Task:
    task = db.get(Task, task_id)
    if not task or task.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


@router.get("", response_model=list[TaskRead])
def list_tasks(
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
):
    cached = cache_get(r, _CACHE_KEY.format(organization_id))
    if cached is not None:
        return cached

    stmt = (
        select(Task)
        .where(Task.organization_id == organization_id)
        .order_by(Task.due_at.asc().nullslast(), Task.created_at.desc())
        .limit(100)
    )
    tasks = list(db.scalars(stmt))
    cache_set(
        r,
        _CACHE_KEY.format(organization_id),
        [TaskRead.model_validate(t).model_dump(mode="json") for t in tasks],
    )
    return tasks


@router.post("", response_model=TaskRead, status_code=201)
def create_task(
    payload: TaskCreate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Task:
    task = Task(organization_id=organization_id, **payload.model_dump())
    db.add(task)
    db.commit()
    db.refresh(task)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return task


@router.patch("/{task_id}/status", response_model=TaskRead)
def update_task_status(
    task_id: uuid.UUID,
    payload: TaskStatusUpdate,
    organization_id: uuid.UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    r: redis_lib.Redis = Depends(get_redis),
) -> Task:
    task = db.get(Task, task_id)
    if not task or task.organization_id != organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    task.status = payload.status
    task.completed_at = datetime.now(UTC) if payload.status == "completed" else None
    db.commit()
    db.refresh(task)
    cache_bust(r, _CACHE_KEY.format(organization_id))
    return task
