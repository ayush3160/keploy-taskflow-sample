from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Attachment, User
from ..schemas.dto import AttachmentIn
from ..security import get_current_user

router = APIRouter(prefix="/attachments", tags=["attachments"])


@router.get("/task/{task_id}")
async def list_for_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (await session.execute(select(Attachment).where(Attachment.task_id == task_id))).scalars().all()
    return [
        {
            "id": str(a.id),
            "filename": a.filename,
            "mime_type": a.mime_type,
            "size_bytes": a.size_bytes,
            "storage_key": a.storage_key,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.post("/task/{task_id}")
async def create_attachment(
    task_id: uuid.UUID,
    body: AttachmentIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        a = Attachment(
            task_id=task_id,
            uploader_id=user.id,
            filename=body.filename,
            mime_type=body.mime_type,
            size_bytes=body.size_bytes,
            storage_key=body.storage_key,
            metadata_json=body.metadata,
        )
        session.add(a)
    return {"id": str(a.id), "storage_key": a.storage_key}


@router.get("/{attachment_id}")
async def get_attachment(
    attachment_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    a = (await session.execute(select(Attachment).where(Attachment.id == attachment_id))).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="attachment not found")
    return {
        "id": str(a.id),
        "filename": a.filename,
        "mime_type": a.mime_type,
        "size_bytes": a.size_bytes,
        "storage_key": a.storage_key,
        "metadata": a.metadata_json,
    }


@router.delete("/{attachment_id}")
async def delete_attachment(
    attachment_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        a = (await session.execute(select(Attachment).where(Attachment.id == attachment_id))).scalar_one_or_none()
        if not a:
            raise HTTPException(status_code=404, detail="attachment not found")
        await session.delete(a)
    return {"ok": True}


@router.get("/{attachment_id}/download-url")
async def download_url(
    attachment_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    a = (await session.execute(select(Attachment).where(Attachment.id == attachment_id))).scalar_one_or_none()
    if not a:
        raise HTTPException(status_code=404, detail="attachment not found")
    return {"url": f"https://files.example.com/{a.storage_key}?sig=demo", "expires_in": 3600}
