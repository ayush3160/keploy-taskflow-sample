from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import ApiKey, User
from ..schemas.dto import ApiKeyIn
from ..security import get_current_user, hash_api_key

router = APIRouter(prefix="/api-keys", tags=["api-keys"])


@router.get("")
async def list_keys(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows = (
        await session.execute(select(ApiKey).where(ApiKey.user_id == user.id))
    ).scalars().all()
    return [
        {
            "id": str(k.id),
            "name": k.name,
            "token_prefix": k.token_prefix,
            "scopes": k.scopes,
            "is_active": k.is_active,
            "created_at": k.created_at.isoformat(),
        }
        for k in rows
    ]


@router.post("")
async def create_key(
    body: ApiKeyIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    token = secrets.token_urlsafe(32)
    prefix = token[:8]
    async with session.begin():
        k = ApiKey(
            user_id=user.id,
            name=body.name,
            token_prefix=prefix,
            token_hash=hash_api_key(token),
            scopes=body.scopes,
        )
        session.add(k)
    return {"id": str(k.id), "token": token, "prefix": prefix}


@router.get("/{key_id}")
async def get_key(
    key_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    k = (
        await session.execute(select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user.id))
    ).scalar_one_or_none()
    if not k:
        raise HTTPException(status_code=404, detail="api key not found")
    return {
        "id": str(k.id),
        "name": k.name,
        "token_prefix": k.token_prefix,
        "scopes": k.scopes,
        "is_active": k.is_active,
    }


@router.post("/{key_id}/revoke")
async def revoke_key(
    key_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        k = (
            await session.execute(select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user.id))
        ).scalar_one_or_none()
        if not k:
            raise HTTPException(status_code=404, detail="api key not found")
        k.is_active = False
        k.revoked_at = datetime.now(timezone.utc)
    return {"ok": True}


@router.post("/{key_id}/rotate")
async def rotate_key(
    key_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        k = (
            await session.execute(select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user.id))
        ).scalar_one_or_none()
        if not k:
            raise HTTPException(status_code=404, detail="api key not found")
        token = secrets.token_urlsafe(32)
        k.token_prefix = token[:8]
        k.token_hash = hash_api_key(token)
        k.is_active = True
        k.revoked_at = None
    return {"id": str(k.id), "token": token, "prefix": k.token_prefix}
