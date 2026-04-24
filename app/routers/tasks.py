from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, delete, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import (
    Activity,
    Project,
    Task,
    TaskDependency,
    TaskLink,
    TaskTag,
    TaskWatcher,
    User,
)
from ..schemas.dto import (
    BulkTaskAssignIn,
    BulkTaskDeleteIn,
    BulkTaskTagIn,
    BulkTaskUpdateIn,
    DependencyIn,
    TaskIn,
    TaskLinkIn,
    TaskOut,
    TaskPatch,
)
from ..security import get_current_user

router = APIRouter(prefix="/tasks", tags=["tasks"])


async def _next_task_number(session: AsyncSession, project_id: uuid.UUID) -> int:
    cur = (
        await session.execute(select(func.coalesce(func.max(Task.number), 0)).where(Task.project_id == project_id))
    ).scalar_one()
    return int(cur) + 1


async def _refresh_tsv(session: AsyncSession, task_id: uuid.UUID) -> None:
    await session.execute(
        text(
            "UPDATE tasks SET search_vector = to_tsvector('english', coalesce(title,'') || ' ' || coalesce(description,'')) WHERE id = :tid"
        ),
        {"tid": task_id},
    )


async def _log_activity(
    session: AsyncSession,
    *,
    task: Task,
    kind: str,
    user_id: uuid.UUID | None,
    payload: dict | None = None,
) -> None:
    project = (await session.execute(select(Project).where(Project.id == task.project_id))).scalar_one()
    session.add(
        Activity(
            org_id=project.org_id,
            project_id=project.id,
            task_id=task.id,
            user_id=user_id,
            kind=kind,
            payload=payload or {},
        )
    )


@router.get("", response_model=list[TaskOut])
async def list_tasks(
    project_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    q = select(Task).order_by(Task.created_at.desc()).limit(limit).offset(offset)
    if project_id:
        q = q.where(Task.project_id == project_id)
    if assignee_id:
        q = q.where(Task.assignee_id == assignee_id)
    if status:
        q = q.where(Task.status == status)
    rows = (await session.execute(q)).scalars().all()
    return rows


@router.post("", response_model=TaskOut)
async def create_task(
    body: TaskIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        num = await _next_task_number(session, body.project_id)
        t = Task(
            project_id=body.project_id,
            title=body.title,
            description=body.description,
            status=body.status,
            priority=body.priority,
            type=body.type,
            assignee_id=body.assignee_id,
            reporter_id=user.id,
            estimate_hours=body.estimate_hours,
            story_points=body.story_points,
            parent_id=body.parent_id,
            due_at=body.due_at,
            labels=body.labels,
            metadata_json=body.metadata,
            number=num,
        )
        session.add(t)
        await session.flush()
        await _refresh_tsv(session, t.id)
        await _log_activity(session, task=t, kind="task.created", user_id=user.id)
    return t


@router.get("/search", response_model=list[TaskOut])
async def search_tasks(
    q: str = Query(..., min_length=1),
    limit: int = 25,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT t.*
        FROM tasks t
        WHERE t.search_vector @@ plainto_tsquery('english', :q)
        ORDER BY ts_rank(t.search_vector, plainto_tsquery('english', :q)) DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, {"q": q, "limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.post("/bulk/update")
async def bulk_update(
    body: BulkTaskUpdateIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    if not body.task_ids:
        return {"updated": 0}
    data = body.patch.model_dump(exclude_unset=True)
    if "metadata" in data:
        data["metadata_json"] = data.pop("metadata")
    async with session.begin():
        result = await session.execute(
            update(Task).where(Task.id.in_(body.task_ids)).values(**data).returning(Task.id)
        )
        ids = [row[0] for row in result.fetchall()]
    return {"updated": len(ids), "ids": [str(i) for i in ids]}


@router.post("/bulk/assign")
async def bulk_assign(
    body: BulkTaskAssignIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        result = await session.execute(
            update(Task)
            .where(Task.id.in_(body.task_ids))
            .values(assignee_id=body.assignee_id)
            .returning(Task.id)
        )
        ids = [row[0] for row in result.fetchall()]
    return {"assigned": len(ids)}


@router.post("/bulk/tag")
async def bulk_tag(
    body: BulkTaskTagIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    inserted = 0
    async with session.begin():
        for tid in body.task_ids:
            for gid in body.tag_ids:
                await session.execute(
                    text(
                        "INSERT INTO task_tags (id, task_id, tag_id, created_at) VALUES (gen_random_uuid(), :tid, :gid, now()) ON CONFLICT DO NOTHING"
                    ),
                    {"tid": tid, "gid": gid},
                )
                inserted += 1
    return {"inserted_pairs": inserted}


@router.post("/bulk/delete")
async def bulk_delete(
    body: BulkTaskDeleteIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        result = await session.execute(
            delete(Task).where(Task.id.in_(body.task_ids)).returning(Task.id)
        )
        ids = [row[0] for row in result.fetchall()]
    return {"deleted": len(ids)}


@router.get("/{task_id}", response_model=TaskOut)
async def get_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    t = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(status_code=404, detail="task not found")
    return t


@router.patch("/{task_id}", response_model=TaskOut)
async def patch_task(
    task_id: uuid.UUID,
    body: TaskPatch,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        t = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="task not found")
        data = body.model_dump(exclude_unset=True)
        if "metadata" in data:
            t.metadata_json = data.pop("metadata")
        for k, v in data.items():
            setattr(t, k, v)
        await _refresh_tsv(session, t.id)
        await _log_activity(session, task=t, kind="task.updated", user_id=user.id, payload=data)
    return t


@router.delete("/{task_id}")
async def delete_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        t = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="task not found")
        await session.delete(t)
    return {"ok": True}


@router.post("/{task_id}/assign")
async def assign_task(
    task_id: uuid.UUID,
    payload: dict,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        t = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="task not found")
        t.assignee_id = uuid.UUID(payload["assignee_id"]) if payload.get("assignee_id") else None
        await _log_activity(session, task=t, kind="task.assigned", user_id=user.id, payload=payload)
    return {"ok": True}


@router.post("/{task_id}/unassign")
async def unassign_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        t = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="task not found")
        t.assignee_id = None
        await _log_activity(session, task=t, kind="task.unassigned", user_id=user.id)
    return {"ok": True}


async def _state_transition(
    session: AsyncSession, task_id: uuid.UUID, new_status: str, user_id: uuid.UUID
) -> Task:
    # SELECT FOR UPDATE in explicit transaction with READ COMMITTED isolation
    async with session.begin():
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
        t = (
            await session.execute(
                select(Task).where(Task.id == task_id).with_for_update()
            )
        ).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="task not found")
        now = datetime.now(timezone.utc)
        t.status = new_status
        if new_status == "in_progress":
            t.started_at = now
        if new_status == "completed":
            t.completed_at = now
        if new_status == "open":
            t.completed_at = None
        await _log_activity(
            session, task=t, kind=f"task.{new_status}", user_id=user_id, payload={"status": new_status}
        )
    return t


@router.post("/{task_id}/start", response_model=TaskOut)
async def start_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return await _state_transition(session, task_id, "in_progress", user.id)


@router.post("/{task_id}/complete", response_model=TaskOut)
async def complete_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return await _state_transition(session, task_id, "completed", user.id)


@router.post("/{task_id}/reopen", response_model=TaskOut)
async def reopen_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return await _state_transition(session, task_id, "open", user.id)


@router.post("/{task_id}/cancel", response_model=TaskOut)
async def cancel_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return await _state_transition(session, task_id, "cancelled", user.id)


@router.get("/{task_id}/subtasks", response_model=list[TaskOut])
async def list_subtasks(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (await session.execute(select(Task).where(Task.parent_id == task_id))).scalars().all()
    return rows


@router.post("/{task_id}/links")
async def add_link(
    task_id: uuid.UUID,
    body: TaskLinkIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        link = TaskLink(task_id=task_id, url=body.url, title=body.title, kind=body.kind)
        session.add(link)
    return {"id": str(link.id), "url": link.url}


@router.get("/{task_id}/links")
async def list_links(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (await session.execute(select(TaskLink).where(TaskLink.task_id == task_id))).scalars().all()
    return [{"id": str(r.id), "url": r.url, "title": r.title, "kind": r.kind} for r in rows]


@router.post("/{task_id}/dependencies")
async def add_dependency(
    task_id: uuid.UUID,
    body: DependencyIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        dep = TaskDependency(task_id=task_id, depends_on_id=body.depends_on_id, kind=body.kind)
        session.add(dep)
    return {"id": str(dep.id)}


@router.get("/{task_id}/dependencies")
async def list_dependencies(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(TaskDependency, Task)
            .join(Task, Task.id == TaskDependency.depends_on_id)
            .where(TaskDependency.task_id == task_id)
        )
    ).all()
    return [
        {
            "id": str(d.id),
            "kind": d.kind,
            "depends_on": {"id": str(t.id), "title": t.title, "status": t.status},
        }
        for (d, t) in rows
    ]


@router.post("/{task_id}/duplicate", response_model=TaskOut)
async def duplicate_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        t = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="task not found")
        num = await _next_task_number(session, t.project_id)
        clone = Task(
            project_id=t.project_id,
            title=t.title + " (copy)",
            description=t.description,
            status="open",
            priority=t.priority,
            type=t.type,
            reporter_id=user.id,
            estimate_hours=t.estimate_hours,
            story_points=t.story_points,
            number=num,
            labels=list(t.labels or []),
            metadata_json=dict(t.metadata_json or {}),
        )
        session.add(clone)
        await session.flush()
        await _refresh_tsv(session, clone.id)
    return clone


@router.post("/{task_id}/move")
async def move_task(
    task_id: uuid.UUID,
    payload: dict,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    new_project_id = payload.get("project_id")
    if not new_project_id:
        raise HTTPException(status_code=400, detail="project_id required")
    async with session.begin():
        t = (await session.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="task not found")
        t.project_id = uuid.UUID(new_project_id)
        t.number = await _next_task_number(session, t.project_id)
        await _log_activity(session, task=t, kind="task.moved", user_id=user.id, payload=payload)
    return {"ok": True, "number": t.number}


@router.post("/{task_id}/watch")
async def watch_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(TaskWatcher).where(TaskWatcher.task_id == task_id, TaskWatcher.user_id == user.id)
            )
        ).scalar_one_or_none()
        if not existing:
            session.add(TaskWatcher(task_id=task_id, user_id=user.id))
    return {"ok": True}


@router.post("/{task_id}/unwatch")
async def unwatch_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(TaskWatcher).where(TaskWatcher.task_id == task_id, TaskWatcher.user_id == user.id)
            )
        ).scalar_one_or_none()
        if existing:
            await session.delete(existing)
    return {"ok": True}
