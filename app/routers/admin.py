from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import (
    AuditLog,
    FeatureFlag,
    MaintenanceMode,
    Project,
    Task,
    User,
)
from ..schemas.dto import FeatureFlagIn
from ..security import get_current_user, make_access_token, require_admin

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/stats")
async def admin_stats(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    users = (await session.execute(select(func.count()).select_from(User))).scalar_one()
    projects = (await session.execute(select(func.count()).select_from(Project))).scalar_one()
    tasks = (await session.execute(select(func.count()).select_from(Task))).scalar_one()
    return {"users": int(users), "projects": int(projects), "tasks": int(tasks)}


@router.post("/users/{user_id}/ban")
async def ban_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    me: User = Depends(require_admin),
):
    async with session.begin():
        u = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not u:
            raise HTTPException(status_code=404, detail="user not found")
        u.is_suspended = True
        session.add(
            AuditLog(actor_id=me.id, action="user.ban", target_type="user", target_id=str(user_id))
        )
    return {"ok": True}


@router.post("/users/{user_id}/unban")
async def unban_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    me: User = Depends(require_admin),
):
    async with session.begin():
        u = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not u:
            raise HTTPException(status_code=404, detail="user not found")
        u.is_suspended = False
        session.add(
            AuditLog(actor_id=me.id, action="user.unban", target_type="user", target_id=str(user_id))
        )
    return {"ok": True}


@router.post("/users/{user_id}/impersonate")
async def impersonate(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    me: User = Depends(require_admin),
):
    u = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not u:
        raise HTTPException(status_code=404, detail="user not found")
    async with session.begin():
        session.add(
            AuditLog(actor_id=me.id, action="impersonate", target_type="user", target_id=str(user_id))
        )
    return {"access_token": make_access_token(u.id, {"imp": str(me.id)}), "token_type": "bearer"}


@router.get("/audit-log")
async def audit_log(
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    rows = (
        await session.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": r.id,
            "action": r.action,
            "actor_id": str(r.actor_id) if r.actor_id else None,
            "target": f"{r.target_type}:{r.target_id}",
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/maintenance/on")
async def maintenance_on(
    payload: dict,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    async with session.begin():
        row = (await session.execute(select(MaintenanceMode).where(MaintenanceMode.id == 1))).scalar_one_or_none()
        if not row:
            row = MaintenanceMode(id=1)
            session.add(row)
        row.enabled = True
        row.message = payload.get("message", "Maintenance in progress")
        row.enabled_at = datetime.now(timezone.utc)
    return {"ok": True}


@router.post("/maintenance/off")
async def maintenance_off(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    async with session.begin():
        row = (await session.execute(select(MaintenanceMode).where(MaintenanceMode.id == 1))).scalar_one_or_none()
        if not row:
            row = MaintenanceMode(id=1, enabled=False)
            session.add(row)
        else:
            row.enabled = False
    return {"ok": True}


@router.get("/feature-flags")
async def list_flags(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    rows = (await session.execute(select(FeatureFlag))).scalars().all()
    return [
        {"key": f.key, "enabled": f.enabled, "description": f.description, "config": f.config}
        for f in rows
    ]


@router.post("/feature-flags")
async def upsert_flag(
    body: FeatureFlagIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    async with session.begin():
        import json
        sql = text(
            """
            INSERT INTO feature_flags (key, enabled, description, config, updated_at)
            VALUES (:key, :enabled, :desc, CAST(:config AS JSONB), now())
            ON CONFLICT (key) DO UPDATE
                SET enabled = EXCLUDED.enabled, description = EXCLUDED.description,
                    config = EXCLUDED.config, updated_at = now()
            """
        )
        await session.execute(
            sql,
            {
                "key": body.key,
                "enabled": body.enabled,
                "desc": body.description,
                "config": json.dumps(body.config),
            },
        )
    return {"ok": True}


@router.post("/reseed")
async def reseed(
    session: AsyncSession = Depends(get_session),
    me: User = Depends(require_admin),
):
    async with session.begin():
        session.add(
            AuditLog(actor_id=me.id, action="reseed.requested", target_type="system", target_id="-")
        )
    return {"ok": True, "message": "reseed must be triggered out-of-process via `python -m app.seed --reset`"}


@router.post("/reset-demo-data")
async def reset_demo_data(
    session: AsyncSession = Depends(get_session),
    me: User = Depends(require_admin),
):
    # lightweight demo reset: wipe audit logs older than epoch "0" no-op
    async with session.begin():
        session.add(
            AuditLog(
                actor_id=me.id, action="demo.reset", target_type="system", target_id="-"
            )
        )
    return {"ok": True}
