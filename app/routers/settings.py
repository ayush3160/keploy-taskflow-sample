from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Setting, User
from ..schemas.dto import SettingIn
from ..security import get_current_user

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
async def list_settings(
    scope: str = "global",
    scope_id: str = "global",
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Setting).where(Setting.scope == scope, Setting.scope_id == scope_id)
        )
    ).scalars().all()
    return [{"key": r.key, "value": r.value, "updated_at": r.updated_at.isoformat()} for r in rows]


@router.get("/get")
async def get_setting(
    scope: str,
    scope_id: str,
    key: str,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    row = (
        await session.execute(
            select(Setting).where(
                Setting.scope == scope, Setting.scope_id == scope_id, Setting.key == key
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="setting not found")
    return {"key": row.key, "value": row.value}


@router.post("/set")
async def set_setting(
    body: SettingIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    # UPSERT via ON CONFLICT DO UPDATE on the unique composite
    async with session.begin():
        sql = text(
            """
            INSERT INTO settings (id, scope, scope_id, key, value, updated_at)
            VALUES (gen_random_uuid(), :scope, :scope_id, :key, CAST(:value AS JSONB), now())
            ON CONFLICT (scope, scope_id, key) DO UPDATE
                SET value = EXCLUDED.value, updated_at = now()
            RETURNING id::text
            """
        )
        import json
        row = (
            await session.execute(
                sql,
                {
                    "scope": body.scope,
                    "scope_id": body.scope_id,
                    "key": body.key,
                    "value": json.dumps(body.value),
                },
            )
        ).mappings().one()
    return {"ok": True, "id": row["id"]}


@router.delete("/delete")
async def delete_setting(
    scope: str,
    scope_id: str,
    key: str,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        await session.execute(
            delete(Setting).where(
                Setting.scope == scope, Setting.scope_id == scope_id, Setting.key == key
            )
        )
    return {"ok": True}


@router.post("/reset")
async def reset_settings(
    scope: str = Query(...),
    scope_id: str = Query(...),
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        await session.execute(
            delete(Setting).where(Setting.scope == scope, Setting.scope_id == scope_id)
        )
    return {"ok": True}
