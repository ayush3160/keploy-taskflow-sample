from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Activity, User
from ..schemas.dto import UserOut, UserPatch
from ..security import get_current_user, require_admin

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.patch("/me", response_model=UserOut)
async def patch_me(
    body: UserPatch,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> User:
    async with session.begin():
        fresh = (await session.execute(select(User).where(User.id == user.id))).scalar_one()
        for k, v in body.model_dump(exclude_unset=True).items():
            setattr(fresh, k, v)
    return fresh


@router.delete("/me")
async def delete_me(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> dict:
    async with session.begin():
        fresh = (await session.execute(select(User).where(User.id == user.id))).scalar_one()
        fresh.is_active = False
    return {"ok": True}


@router.get("", response_model=list[UserOut])
async def list_users(
    limit: int = Query(50, le=200),
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
        )
    ).scalars().all()
    return rows


@router.get("/search", response_model=list[UserOut])
async def search_users(
    q: str = Query(..., min_length=1),
    limit: int = 25,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    pattern = f"%{q}%"
    rows = (
        await session.execute(
            select(User)
            .where(or_(User.email.ilike(pattern), User.username.ilike(pattern), User.full_name.ilike(pattern)))
            .limit(limit)
        )
    ).scalars().all()
    return rows


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
) -> User:
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    return user


@router.get("/{user_id}/activity")
async def user_activity(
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
    return [
        {"id": str(r.id), "kind": r.kind, "payload": r.payload, "created_at": r.created_at.isoformat()}
        for r in rows
    ]


@router.post("/{user_id}/suspend", response_model=UserOut)
async def suspend_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    async with session.begin():
        u = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not u:
            raise HTTPException(status_code=404, detail="user not found")
        u.is_suspended = True
    return u


@router.post("/{user_id}/unsuspend", response_model=UserOut)
async def unsuspend_user(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    async with session.begin():
        u = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not u:
            raise HTTPException(status_code=404, detail="user not found")
        u.is_suspended = False
    return u


@router.post("/me/avatar")
async def set_avatar(
    payload: dict,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    url = payload.get("url") or ""
    async with session.begin():
        fresh = (await session.execute(select(User).where(User.id == user.id))).scalar_one()
        fresh.avatar_url = url
    return {"ok": True, "avatar_url": url}
