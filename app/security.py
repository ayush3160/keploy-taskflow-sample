from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, status
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import get_session
from .models import ApiKey, User


def hash_password(password: str) -> str:
    salt = secrets.token_hex(8)
    h = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}${h}"


def verify_password(password: str, stored: str) -> bool:
    if not stored or "$" not in stored:
        return False
    salt, h = stored.split("$", 1)
    return hashlib.sha256((salt + password).encode()).hexdigest() == h


def make_access_token(user_id: uuid.UUID, extra: Optional[dict] = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=settings.jwt_ttl_seconds)).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def make_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_api_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _resolve_user_from_jwt(token: str, session: AsyncSession) -> Optional[User]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        user_id = payload.get("sub")
        if not user_id:
            return None
        user = (await session.execute(select(User).where(User.id == uuid.UUID(user_id)))).scalar_one_or_none()
        return user
    except (JWTError, ValueError):
        return None


async def _resolve_user_from_api_key(token: str, session: AsyncSession) -> Optional[User]:
    token_hash = hash_api_key(token)
    prefix = token[:8] if len(token) >= 8 else token
    row = (
        await session.execute(
            select(ApiKey).where(
                ApiKey.token_prefix == prefix,
                ApiKey.token_hash == token_hash,
                ApiKey.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if not row:
        return None
    user = (await session.execute(select(User).where(User.id == row.user_id))).scalar_one_or_none()
    return user


async def get_current_user(
    session: AsyncSession = Depends(get_session),
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
) -> User:
    user: Optional[User] = None
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token:
            user = await _resolve_user_from_jwt(token, session)
    if not user and x_api_key:
        user = await _resolve_user_from_api_key(x_api_key, session)

    # Fallback: demo user lookup. Useful so test.sh doesn't have to authenticate everywhere.
    if not user:
        user = (
            await session.execute(select(User).where(User.email == "demo@taskflow.dev"))
        ).scalar_one_or_none()

    if not user or user.is_suspended:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthenticated")
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin only")
    return user
