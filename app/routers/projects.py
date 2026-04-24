from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import (
    Activity,
    Project,
    ProjectMember,
    ProjectPin,
    Task,
    User,
)
from ..schemas.dto import MemberIn, ProjectIn, ProjectOut, ProjectPatch
from ..security import get_current_user

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
async def list_projects(
    limit: int = 50,
    offset: int = 0,
    org_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    q = select(Project).order_by(Project.created_at.desc()).limit(limit).offset(offset)
    if org_id is not None:
        q = q.where(Project.org_id == org_id)
    rows = (await session.execute(q)).scalars().all()
    return rows


@router.post("", response_model=ProjectOut)
async def create_project(
    body: ProjectIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        p = Project(
            org_id=body.org_id,
            key=body.key,
            name=body.name,
            description=body.description,
            color=body.color,
            visibility=body.visibility,
            lead_id=user.id,
            labels=body.labels,
            metadata_json=body.metadata,
        )
        session.add(p)
        await session.flush()
        session.add(ProjectMember(project_id=p.id, user_id=user.id, role="lead"))
        await session.execute(
            text(
                "UPDATE projects SET search_vector = to_tsvector('english', coalesce(name,'') || ' ' || coalesce(description,'')) WHERE id = :pid"
            ),
            {"pid": p.id},
        )
    return p


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    p = (await session.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if not p:
        raise HTTPException(status_code=404, detail="project not found")
    return p


@router.patch("/{project_id}", response_model=ProjectOut)
async def patch_project(
    project_id: uuid.UUID,
    body: ProjectPatch,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        p = (await session.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
        if not p:
            raise HTTPException(status_code=404, detail="project not found")
        data = body.model_dump(exclude_unset=True)
        if "metadata" in data:
            p.metadata_json = data.pop("metadata")
        for k, v in data.items():
            setattr(p, k, v)
        await session.execute(
            text(
                "UPDATE projects SET search_vector = to_tsvector('english', coalesce(name,'') || ' ' || coalesce(description,'')) WHERE id = :pid"
            ),
            {"pid": p.id},
        )
    return p


@router.delete("/{project_id}")
async def delete_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        p = (await session.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
        if not p:
            raise HTTPException(status_code=404, detail="project not found")
        await session.delete(p)
    return {"ok": True}


@router.get("/{project_id}/members")
async def list_project_members(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(ProjectMember, User)
            .join(User, User.id == ProjectMember.user_id)
            .where(ProjectMember.project_id == project_id)
        )
    ).all()
    return [
        {
            "user_id": str(u.id),
            "username": u.username,
            "role": pm.role,
            "added_at": pm.added_at.isoformat(),
        }
        for (pm, u) in rows
    ]


@router.post("/{project_id}/members")
async def add_project_member(
    project_id: uuid.UUID,
    body: MemberIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(ProjectMember).where(
                    ProjectMember.project_id == project_id, ProjectMember.user_id == body.user_id
                )
            )
        ).scalar_one_or_none()
        if existing:
            return {"ok": True, "id": str(existing.id)}
        m = ProjectMember(project_id=project_id, user_id=body.user_id, role=body.role)
        session.add(m)
    return {"ok": True, "id": str(m.id)}


@router.post("/{project_id}/archive", response_model=ProjectOut)
async def archive_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        p = (await session.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
        if not p:
            raise HTTPException(status_code=404, detail="project not found")
        p.status = "archived"
    return p


@router.post("/{project_id}/unarchive", response_model=ProjectOut)
async def unarchive_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        p = (await session.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
        if not p:
            raise HTTPException(status_code=404, detail="project not found")
        p.status = "active"
    return p


@router.post("/{project_id}/clone", response_model=ProjectOut)
async def clone_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        p = (await session.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
        if not p:
            raise HTTPException(status_code=404, detail="project not found")
        clone = Project(
            org_id=p.org_id,
            key=p.key + "C",
            name=p.name + " (copy)",
            description=p.description,
            color=p.color,
            visibility=p.visibility,
            lead_id=user.id,
            labels=list(p.labels or []),
            metadata_json=dict(p.metadata_json or {}),
        )
        session.add(clone)
        await session.flush()
        session.add(ProjectMember(project_id=clone.id, user_id=user.id, role="lead"))
    return clone


@router.get("/{project_id}/stats")
async def project_stats(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Task.status, func.count()).where(Task.project_id == project_id).group_by(Task.status)
        )
    ).all()
    total = (
        await session.execute(
            select(func.count()).select_from(Task).where(Task.project_id == project_id)
        )
    ).scalar_one()
    return {
        "project_id": str(project_id),
        "total": int(total),
        "by_status": {s: int(c) for s, c in rows},
    }


@router.get("/{project_id}/tasks")
async def get_project_tasks(
    project_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Task)
            .where(Task.project_id == project_id)
            .order_by(Task.number.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return [
        {
            "id": str(t.id),
            "number": t.number,
            "title": t.title,
            "status": t.status,
            "priority": t.priority,
            "assignee_id": str(t.assignee_id) if t.assignee_id else None,
        }
        for t in rows
    ]


@router.get("/{project_id}/activity")
async def get_project_activity(
    project_id: uuid.UUID,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Activity)
            .where(Activity.project_id == project_id)
            .order_by(Activity.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {"id": str(r.id), "kind": r.kind, "payload": r.payload, "created_at": r.created_at.isoformat()}
        for r in rows
    ]


@router.post("/{project_id}/pin")
async def pin_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(ProjectPin).where(
                    ProjectPin.project_id == project_id, ProjectPin.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if existing:
            return {"ok": True}
        session.add(ProjectPin(project_id=project_id, user_id=user.id))
    return {"ok": True}


@router.post("/{project_id}/unpin")
async def unpin_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(ProjectPin).where(
                    ProjectPin.project_id == project_id, ProjectPin.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if existing:
            await session.delete(existing)
    return {"ok": True}
