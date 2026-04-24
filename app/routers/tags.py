from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Tag, Task, TaskTag, User
from ..schemas.dto import TagIn, TagOut, TagPatch, TagReplaceIn
from ..security import get_current_user

router = APIRouter(prefix="/tags", tags=["tags"])


@router.get("", response_model=list[TagOut])
async def list_tags(
    org_id: uuid.UUID | None = None,
    limit: int = 100,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    q = select(Tag).order_by(Tag.name.asc()).limit(limit).offset(offset)
    if org_id:
        q = q.where(Tag.org_id == org_id)
    rows = (await session.execute(q)).scalars().all()
    return rows


@router.post("", response_model=TagOut)
async def create_tag(
    body: TagIn, session: AsyncSession = Depends(get_session), _: User = Depends(get_current_user)
):
    async with session.begin():
        # UPSERT via ON CONFLICT DO UPDATE
        sql = text(
            """
            INSERT INTO tags (id, org_id, name, color, description, created_at)
            VALUES (gen_random_uuid(), :org_id, :name, :color, :description, now())
            ON CONFLICT (org_id, name) DO UPDATE
                SET color = EXCLUDED.color, description = EXCLUDED.description
            RETURNING id, org_id, name, color, description
            """
        )
        row = (
            await session.execute(
                sql,
                {
                    "org_id": body.org_id,
                    "name": body.name,
                    "color": body.color,
                    "description": body.description,
                },
            )
        ).mappings().one()
    return dict(row)


@router.get("/{tag_id}", response_model=TagOut)
async def get_tag(
    tag_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    t = (await session.execute(select(Tag).where(Tag.id == tag_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(status_code=404, detail="tag not found")
    return t


@router.patch("/{tag_id}", response_model=TagOut)
async def patch_tag(
    tag_id: uuid.UUID,
    body: TagPatch,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        t = (await session.execute(select(Tag).where(Tag.id == tag_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="tag not found")
        for k, v in body.model_dump(exclude_unset=True).items():
            setattr(t, k, v)
    return t


@router.delete("/{tag_id}")
async def delete_tag(
    tag_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        t = (await session.execute(select(Tag).where(Tag.id == tag_id))).scalar_one_or_none()
        if not t:
            raise HTTPException(status_code=404, detail="tag not found")
        await session.delete(t)
    return {"ok": True}


@router.get("/{tag_id}/tasks")
async def tasks_for_tag(
    tag_id: uuid.UUID,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Task)
            .join(TaskTag, TaskTag.task_id == Task.id)
            .where(TaskTag.tag_id == tag_id)
            .limit(limit)
        )
    ).scalars().all()
    return [{"id": str(t.id), "title": t.title, "status": t.status} for t in rows]


@router.post("/tasks/{task_id}/add/{tag_id}")
async def add_tag_to_task(
    task_id: uuid.UUID,
    tag_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(TaskTag).where(TaskTag.task_id == task_id, TaskTag.tag_id == tag_id)
            )
        ).scalar_one_or_none()
        if not existing:
            session.add(TaskTag(task_id=task_id, tag_id=tag_id))
    return {"ok": True}


@router.delete("/tasks/{task_id}/remove/{tag_id}")
async def remove_tag_from_task(
    task_id: uuid.UUID,
    tag_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(TaskTag).where(TaskTag.task_id == task_id, TaskTag.tag_id == tag_id)
            )
        ).scalar_one_or_none()
        if existing:
            await session.delete(existing)
    return {"ok": True}


@router.post("/tasks/{task_id}/replace")
async def replace_tags_on_task(
    task_id: uuid.UUID,
    body: TagReplaceIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        await session.execute(delete(TaskTag).where(TaskTag.task_id == task_id))
        for tag_id in body.tag_ids:
            session.add(TaskTag(task_id=task_id, tag_id=tag_id))
    return {"ok": True, "count": len(body.tag_ids)}
