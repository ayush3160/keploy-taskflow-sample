from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Activity, AuditLog, User
from ..security import get_current_user, require_admin

router = APIRouter(prefix="/activity", tags=["activity"])


def _ser(a: Activity) -> dict:
    return {
        "id": str(a.id),
        "org_id": str(a.org_id) if a.org_id else None,
        "project_id": str(a.project_id) if a.project_id else None,
        "task_id": str(a.task_id) if a.task_id else None,
        "user_id": str(a.user_id) if a.user_id else None,
        "kind": a.kind,
        "payload": a.payload,
        "created_at": a.created_at.isoformat(),
    }


@router.get("/global")
async def global_feed(
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Activity).order_by(Activity.created_at.desc()).limit(limit).offset(offset)
        )
    ).scalars().all()
    return [_ser(r) for r in rows]


@router.get("/project/{project_id}")
async def project_feed(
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
    return [_ser(r) for r in rows]


@router.get("/user/{user_id}")
async def user_feed(
    user_id: uuid.UUID,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Activity)
            .where(Activity.user_id == user_id)
            .order_by(Activity.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [_ser(r) for r in rows]


@router.get("/task/{task_id}")
async def task_feed(
    task_id: uuid.UUID,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Activity)
            .where(Activity.task_id == task_id)
            .order_by(Activity.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [_ser(r) for r in rows]


@router.get("/admin/audit")
async def admin_audit(
    limit: int = 100,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    rows = (
        await session.execute(
            select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "actor_id": str(r.actor_id) if r.actor_id else None,
            "action": r.action,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "payload": r.payload,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
