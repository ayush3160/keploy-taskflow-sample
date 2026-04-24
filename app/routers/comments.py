from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Comment, CommentReaction, User
from ..schemas.dto import CommentIn, CommentOut, ReactionIn
from ..security import get_current_user

router = APIRouter(prefix="/comments", tags=["comments"])


async def _refresh_tsv(session: AsyncSession, comment_id: uuid.UUID) -> None:
    await session.execute(
        text(
            "UPDATE comments SET search_vector = to_tsvector('english', coalesce(body,'')) WHERE id = :cid"
        ),
        {"cid": comment_id},
    )


@router.get("/task/{task_id}", response_model=list[CommentOut])
async def list_for_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Comment).where(Comment.task_id == task_id).order_by(Comment.created_at.asc())
        )
    ).scalars().all()
    return rows


@router.post("/task/{task_id}", response_model=CommentOut)
async def create_comment(
    task_id: uuid.UUID,
    body: CommentIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        c = Comment(task_id=task_id, author_id=user.id, body=body.body)
        session.add(c)
        await session.flush()
        await _refresh_tsv(session, c.id)
    return c


@router.get("/{comment_id}", response_model=CommentOut)
async def get_comment(
    comment_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    c = (await session.execute(select(Comment).where(Comment.id == comment_id))).scalar_one_or_none()
    if not c:
        raise HTTPException(status_code=404, detail="comment not found")
    return c


@router.patch("/{comment_id}", response_model=CommentOut)
async def edit_comment(
    comment_id: uuid.UUID,
    body: CommentIn,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        c = (await session.execute(select(Comment).where(Comment.id == comment_id))).scalar_one_or_none()
        if not c:
            raise HTTPException(status_code=404, detail="comment not found")
        c.body = body.body
        c.is_edited = True
        await _refresh_tsv(session, c.id)
    return c


@router.delete("/{comment_id}")
async def delete_comment(
    comment_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    async with session.begin():
        c = (await session.execute(select(Comment).where(Comment.id == comment_id))).scalar_one_or_none()
        if not c:
            raise HTTPException(status_code=404, detail="comment not found")
        await session.delete(c)
    return {"ok": True}


@router.post("/{comment_id}/react")
async def react_comment(
    comment_id: uuid.UUID,
    body: ReactionIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(CommentReaction).where(
                    CommentReaction.comment_id == comment_id,
                    CommentReaction.user_id == user.id,
                    CommentReaction.emoji == body.emoji,
                )
            )
        ).scalar_one_or_none()
        if existing:
            return {"ok": True}
        r = CommentReaction(comment_id=comment_id, user_id=user.id, emoji=body.emoji)
        session.add(r)
    return {"ok": True, "id": str(r.id)}


@router.delete("/{comment_id}/react/{emoji}")
async def unreact_comment(
    comment_id: uuid.UUID,
    emoji: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    async with session.begin():
        existing = (
            await session.execute(
                select(CommentReaction).where(
                    CommentReaction.comment_id == comment_id,
                    CommentReaction.user_id == user.id,
                    CommentReaction.emoji == emoji,
                )
            )
        ).scalar_one_or_none()
        if existing:
            await session.delete(existing)
    return {"ok": True}


@router.get("/search/full")
async def search_comments(
    q: str = Query(..., min_length=1),
    limit: int = 25,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT c.id, c.task_id, c.body, c.created_at,
               ts_rank(c.search_vector, plainto_tsquery('english', :q)) AS rank
        FROM comments c
        WHERE c.search_vector @@ plainto_tsquery('english', :q)
        ORDER BY rank DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, {"q": q, "limit": limit})).mappings().all()
    return [
        {"id": str(r["id"]), "task_id": str(r["task_id"]), "body": r["body"], "rank": float(r["rank"])}
        for r in rows
    ]
