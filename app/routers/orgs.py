from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import (
    Organization,
    OrgInvite,
    OrgMembership,
    Project,
    Task,
    User,
)
from ..schemas.dto import InviteIn, MemberIn, MemberPatch, OrgIn, OrgOut, OrgPatch
from ..security import get_current_user

router = APIRouter(prefix="/orgs", tags=["orgs"])


@router.get("", response_model=list[OrgOut])
async def list_orgs(
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Organization).order_by(Organization.created_at.desc()).limit(limit).offset(offset)
        )
    ).scalars().all()
    return rows


@router.post("", response_model=OrgOut)
async def create_org(
    body: OrgIn, session: AsyncSession = Depends(get_session), user: User = Depends(get_current_user)
):
    async with session.begin():
        org = Organization(
            slug=body.slug,
            name=body.name,
            description=body.description,
            owner_id=user.id,
            plan=body.plan,
            settings=body.settings,
        )
        session.add(org)
        await session.flush()
        session.add(OrgMembership(org_id=org.id, user_id=user.id, role="owner"))
    return org


@router.get("/{org_id}", response_model=OrgOut)
async def get_org(
    org_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    org = (await session.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="org not found")
    return org


@router.patch("/{org_id}", response_model=OrgOut)
async def patch_org(
    org_id: uuid.UUID,
    body: OrgPatch,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        org = (await session.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
        if not org:
            raise HTTPException(status_code=404, detail="org not found")
        for k, v in body.model_dump(exclude_unset=True).items():
            setattr(org, k, v)
    return org


@router.delete("/{org_id}")
async def delete_org(
    org_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        org = (await session.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
        if not org:
            raise HTTPException(status_code=404, detail="org not found")
        await session.delete(org)
    return {"ok": True}


@router.get("/{org_id}/members")
async def list_members(
    org_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(OrgMembership, User)
            .join(User, User.id == OrgMembership.user_id)
            .where(OrgMembership.org_id == org_id)
        )
    ).all()
    return [
        {
            "membership_id": str(m.id),
            "user_id": str(u.id),
            "email": u.email,
            "username": u.username,
            "role": m.role,
            "status": m.status,
            "joined_at": m.joined_at.isoformat(),
        }
        for (m, u) in rows
    ]


@router.post("/{org_id}/members")
async def add_member(
    org_id: uuid.UUID,
    body: MemberIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(OrgMembership).where(
                    OrgMembership.org_id == org_id, OrgMembership.user_id == body.user_id
                )
            )
        ).scalar_one_or_none()
        if existing:
            return {"ok": True, "id": str(existing.id), "role": existing.role}
        m = OrgMembership(org_id=org_id, user_id=body.user_id, role=body.role)
        session.add(m)
    return {"ok": True, "id": str(m.id), "role": m.role}


@router.patch("/{org_id}/members/{user_id}")
async def patch_member(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    body: MemberPatch,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        m = (
            await session.execute(
                select(OrgMembership).where(
                    OrgMembership.org_id == org_id, OrgMembership.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if not m:
            raise HTTPException(status_code=404, detail="membership not found")
        m.role = body.role
    return {"ok": True}


@router.delete("/{org_id}/members/{user_id}")
async def remove_member(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        m = (
            await session.execute(
                select(OrgMembership).where(
                    OrgMembership.org_id == org_id, OrgMembership.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if not m:
            raise HTTPException(status_code=404, detail="membership not found")
        await session.delete(m)
    return {"ok": True}


@router.get("/{org_id}/stats")
async def org_stats(
    org_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    member_count = (
        await session.execute(
            select(func.count()).select_from(OrgMembership).where(OrgMembership.org_id == org_id)
        )
    ).scalar_one()
    project_count = (
        await session.execute(
            select(func.count()).select_from(Project).where(Project.org_id == org_id)
        )
    ).scalar_one()
    task_count = (
        await session.execute(
            select(func.count())
            .select_from(Task)
            .join(Project, Project.id == Task.project_id)
            .where(Project.org_id == org_id)
        )
    ).scalar_one()
    return {
        "org_id": str(org_id),
        "members": int(member_count),
        "projects": int(project_count),
        "tasks": int(task_count),
    }


@router.post("/{org_id}/transfer-ownership")
async def transfer_ownership(
    org_id: uuid.UUID,
    payload: dict,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    new_owner = payload.get("new_owner_id")
    if not new_owner:
        raise HTTPException(status_code=400, detail="new_owner_id required")
    async with session.begin():
        org = (await session.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
        if not org:
            raise HTTPException(status_code=404, detail="org not found")
        org.owner_id = uuid.UUID(new_owner)
    return {"ok": True}


@router.get("/{org_id}/invites")
async def list_invites(
    org_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(OrgInvite).where(OrgInvite.org_id == org_id).order_by(OrgInvite.created_at.desc())
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "email": r.email,
            "role": r.role,
            "status": r.status,
            "token": r.token,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/{org_id}/invites")
async def create_invite(
    org_id: uuid.UUID,
    body: InviteIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        inv = OrgInvite(
            org_id=org_id,
            email=body.email,
            role=body.role,
            token=secrets.token_urlsafe(16),
            invited_by=user.id,
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        session.add(inv)
    return {"id": str(inv.id), "token": inv.token, "email": inv.email, "role": inv.role}
