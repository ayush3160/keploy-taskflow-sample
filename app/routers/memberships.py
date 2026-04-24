from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Organization, OrgInvite, OrgMembership, User
from ..security import get_current_user

router = APIRouter(prefix="/memberships", tags=["memberships"])


@router.post("/invites/{token}/accept")
async def accept_invite(
    token: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        inv = (
            await session.execute(select(OrgInvite).where(OrgInvite.token == token))
        ).scalar_one_or_none()
        if not inv or inv.status != "pending":
            raise HTTPException(status_code=400, detail="invalid invite")
        inv.status = "accepted"
        existing = (
            await session.execute(
                select(OrgMembership).where(
                    OrgMembership.org_id == inv.org_id, OrgMembership.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if not existing:
            session.add(OrgMembership(org_id=inv.org_id, user_id=user.id, role=inv.role))
    return {"ok": True, "org_id": str(inv.org_id)}


@router.post("/invites/{token}/decline")
async def decline_invite(
    token: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        inv = (
            await session.execute(select(OrgInvite).where(OrgInvite.token == token))
        ).scalar_one_or_none()
        if not inv or inv.status != "pending":
            raise HTTPException(status_code=400, detail="invalid invite")
        inv.status = "declined"
    return {"ok": True}


@router.post("/orgs/{org_id}/leave")
async def leave_org(
    org_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        m = (
            await session.execute(
                select(OrgMembership).where(
                    OrgMembership.org_id == org_id, OrgMembership.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if not m:
            raise HTTPException(status_code=404, detail="not a member")
        await session.delete(m)
    return {"ok": True}


@router.get("/mine")
async def list_my_orgs(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Organization, OrgMembership.role)
            .join(OrgMembership, OrgMembership.org_id == Organization.id)
            .where(OrgMembership.user_id == user.id)
        )
    ).all()
    return [
        {"id": str(o.id), "slug": o.slug, "name": o.name, "role": role}
        for (o, role) in rows
    ]
