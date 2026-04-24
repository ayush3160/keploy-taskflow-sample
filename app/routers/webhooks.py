from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import User, Webhook, WebhookDelivery
from ..schemas.dto import WebhookIn, WebhookPatch
from ..security import get_current_user

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.get("")
async def list_webhooks(
    org_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    q = select(Webhook).order_by(Webhook.created_at.desc())
    if org_id:
        q = q.where(Webhook.org_id == org_id)
    rows = (await session.execute(q)).scalars().all()
    return [
        {
            "id": str(w.id),
            "org_id": str(w.org_id),
            "url": w.url,
            "events": w.events,
            "is_active": w.is_active,
        }
        for w in rows
    ]


@router.post("")
async def create_webhook(
    body: WebhookIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        w = Webhook(
            org_id=body.org_id,
            url=body.url,
            events=body.events,
            secret=body.secret,
            metadata_json=body.metadata,
        )
        session.add(w)
    return {"id": str(w.id)}


@router.get("/{webhook_id}")
async def get_webhook(
    webhook_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    w = (await session.execute(select(Webhook).where(Webhook.id == webhook_id))).scalar_one_or_none()
    if not w:
        raise HTTPException(status_code=404, detail="webhook not found")
    return {
        "id": str(w.id),
        "org_id": str(w.org_id),
        "url": w.url,
        "events": w.events,
        "is_active": w.is_active,
        "metadata": w.metadata_json,
    }


@router.patch("/{webhook_id}")
async def patch_webhook(
    webhook_id: uuid.UUID,
    body: WebhookPatch,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        w = (await session.execute(select(Webhook).where(Webhook.id == webhook_id))).scalar_one_or_none()
        if not w:
            raise HTTPException(status_code=404, detail="webhook not found")
        data = body.model_dump(exclude_unset=True)
        if "metadata" in data:
            w.metadata_json = data.pop("metadata")
        for k, v in data.items():
            setattr(w, k, v)
    return {"ok": True}


@router.delete("/{webhook_id}")
async def delete_webhook(
    webhook_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        w = (await session.execute(select(Webhook).where(Webhook.id == webhook_id))).scalar_one_or_none()
        if not w:
            raise HTTPException(status_code=404, detail="webhook not found")
        await session.delete(w)
    return {"ok": True}


@router.post("/{webhook_id}/test")
async def test_webhook(
    webhook_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        w = (await session.execute(select(Webhook).where(Webhook.id == webhook_id))).scalar_one_or_none()
        if not w:
            raise HTTPException(status_code=404, detail="webhook not found")
        d = WebhookDelivery(
            webhook_id=w.id,
            event="test",
            status_code=200,
            response_body="ok",
            payload={"ping": True},
            succeeded=True,
        )
        session.add(d)
    return {"ok": True, "delivery_id": str(d.id)}


@router.get("/{webhook_id}/deliveries")
async def list_deliveries(
    webhook_id: uuid.UUID,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(WebhookDelivery)
            .where(WebhookDelivery.webhook_id == webhook_id)
            .order_by(WebhookDelivery.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(d.id),
            "event": d.event,
            "status_code": d.status_code,
            "succeeded": d.succeeded,
            "attempt": d.attempt,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]
