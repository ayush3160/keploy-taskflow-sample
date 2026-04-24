from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Notification, NotificationSetting, User
from ..schemas.dto import NotificationSettingsPatch
from ..security import get_current_user

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
async def list_notifications(
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return [
        {
            "id": str(n.id),
            "kind": n.kind,
            "title": n.title,
            "body": n.body,
            "payload": n.payload,
            "read_at": n.read_at.isoformat() if n.read_at else None,
            "created_at": n.created_at.isoformat(),
        }
        for n in rows
    ]


@router.post("/{notification_id}/read")
async def mark_read(
    notification_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        n = (
            await session.execute(
                select(Notification).where(
                    Notification.id == notification_id, Notification.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if not n:
            raise HTTPException(status_code=404, detail="notification not found")
        n.read_at = datetime.now(timezone.utc)
    return {"ok": True}


@router.post("/read-all")
async def mark_all_read(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        await session.execute(
            update(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
            .values(read_at=datetime.now(timezone.utc))
        )
    return {"ok": True}


@router.delete("/{notification_id}")
async def delete_notification(
    notification_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        n = (
            await session.execute(
                select(Notification).where(
                    Notification.id == notification_id, Notification.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if not n:
            raise HTTPException(status_code=404, detail="notification not found")
        await session.delete(n)
    return {"ok": True}


@router.get("/unread-count")
async def unread_count(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    count = (
        await session.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
    ).scalar_one()
    return {"unread": int(count)}


@router.get("/settings")
async def get_settings(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    row = (
        await session.execute(select(NotificationSetting).where(NotificationSetting.user_id == user.id))
    ).scalar_one_or_none()
    if not row:
        return {
            "user_id": str(user.id),
            "email_enabled": True,
            "push_enabled": True,
            "digest": "daily",
            "muted_kinds": [],
            "preferences": {},
        }
    return {
        "user_id": str(row.user_id),
        "email_enabled": row.email_enabled,
        "push_enabled": row.push_enabled,
        "digest": row.digest,
        "muted_kinds": row.muted_kinds,
        "preferences": row.preferences,
    }


@router.patch("/settings")
async def patch_settings(
    body: NotificationSettingsPatch,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        row = (
            await session.execute(
                select(NotificationSetting).where(NotificationSetting.user_id == user.id)
            )
        ).scalar_one_or_none()
        if not row:
            row = NotificationSetting(user_id=user.id)
            session.add(row)
        for k, v in body.model_dump(exclude_unset=True).items():
            setattr(row, k, v)
    return {"ok": True}
