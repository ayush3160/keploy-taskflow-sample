from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import PasswordResetToken, RefreshToken, User
from ..schemas.dto import (
    LoginIn,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
    RefreshIn,
    SignupIn,
    TokenOut,
)
from ..security import (
    hash_password,
    make_access_token,
    make_refresh_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", response_model=TokenOut)
async def signup(body: SignupIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    async with session.begin():
        existing = (
            await session.execute(select(User).where(User.email == body.email))
        ).scalar_one_or_none()
        if existing:
            raise HTTPException(status_code=409, detail="email already registered")
        user = User(
            email=body.email,
            username=body.username,
            full_name=body.full_name,
            password_hash=hash_password(body.password),
        )
        session.add(user)
        await session.flush()
        rt = RefreshToken(
            user_id=user.id,
            token=make_refresh_token(),
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        session.add(rt)
    return TokenOut(access_token=make_access_token(user.id), refresh_token=rt.token)


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    user = (await session.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid credentials")
    async with session.begin():
        rt = RefreshToken(
            user_id=user.id,
            token=make_refresh_token(),
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        session.add(rt)
        user.last_seen_at = datetime.now(timezone.utc)
    return TokenOut(access_token=make_access_token(user.id), refresh_token=rt.token)


@router.post("/refresh", response_model=TokenOut)
async def refresh(body: RefreshIn, session: AsyncSession = Depends(get_session)) -> TokenOut:
    rt = (
        await session.execute(select(RefreshToken).where(RefreshToken.token == body.refresh_token))
    ).scalar_one_or_none()
    if not rt or rt.revoked_at is not None or rt.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="invalid refresh token")
    async with session.begin():
        rt.revoked_at = datetime.now(timezone.utc)
        new_rt = RefreshToken(
            user_id=rt.user_id,
            token=make_refresh_token(),
            expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        )
        session.add(new_rt)
    return TokenOut(access_token=make_access_token(rt.user_id), refresh_token=new_rt.token)


@router.post("/logout")
async def logout(body: RefreshIn, session: AsyncSession = Depends(get_session)) -> dict:
    async with session.begin():
        rt = (
            await session.execute(select(RefreshToken).where(RefreshToken.token == body.refresh_token))
        ).scalar_one_or_none()
        if rt and rt.revoked_at is None:
            rt.revoked_at = datetime.now(timezone.utc)
    return {"ok": True}


@router.post("/password-reset/request")
async def password_reset_request(
    body: PasswordResetRequestIn, session: AsyncSession = Depends(get_session)
) -> dict:
    user = (await session.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if not user:
        return {"ok": True}
    async with session.begin():
        token = secrets.token_urlsafe(32)
        prt = PasswordResetToken(
            user_id=user.id,
            token=token,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        session.add(prt)
    return {"ok": True, "token": token}


@router.post("/password-reset/confirm")
async def password_reset_confirm(
    body: PasswordResetConfirmIn, session: AsyncSession = Depends(get_session)
) -> dict:
    prt = (
        await session.execute(select(PasswordResetToken).where(PasswordResetToken.token == body.token))
    ).scalar_one_or_none()
    if not prt or prt.consumed_at is not None or prt.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="invalid token")
    async with session.begin():
        user = (await session.execute(select(User).where(User.id == prt.user_id))).scalar_one()
        user.password_hash = hash_password(body.new_password)
        prt.consumed_at = datetime.now(timezone.utc)
    return {"ok": True}
