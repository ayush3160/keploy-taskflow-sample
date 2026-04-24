from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import User
from ..security import get_current_user

router = APIRouter(prefix="/search", tags=["search"])


@router.get("/global")
async def global_search(
    q: str = Query(..., min_length=1),
    limit: int = 10,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        (SELECT 'task'::text AS kind, id::text, title AS label,
                ts_rank(search_vector, plainto_tsquery('english', :q)) AS rank
         FROM tasks
         WHERE search_vector @@ plainto_tsquery('english', :q)
         ORDER BY rank DESC LIMIT :limit)
        UNION ALL
        (SELECT 'project'::text AS kind, id::text, name AS label,
                ts_rank(search_vector, plainto_tsquery('english', :q)) AS rank
         FROM projects
         WHERE search_vector @@ plainto_tsquery('english', :q)
         ORDER BY rank DESC LIMIT :limit)
        UNION ALL
        (SELECT 'comment'::text AS kind, id::text, substr(body,1,80) AS label,
                ts_rank(search_vector, plainto_tsquery('english', :q)) AS rank
         FROM comments
         WHERE search_vector @@ plainto_tsquery('english', :q)
         ORDER BY rank DESC LIMIT :limit)
        """
    )
    rows = (await session.execute(sql, {"q": q, "limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.get("/tasks")
async def search_tasks(
    q: str = Query(..., min_length=1),
    limit: int = 25,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT id::text, title, status, priority,
               ts_rank(search_vector, plainto_tsquery('english', :q)) AS rank
        FROM tasks
        WHERE search_vector @@ plainto_tsquery('english', :q)
        ORDER BY rank DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, {"q": q, "limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.get("/projects")
async def search_projects(
    q: str = Query(..., min_length=1),
    limit: int = 25,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT id::text, name, description,
               ts_rank(search_vector, plainto_tsquery('english', :q)) AS rank
        FROM projects
        WHERE search_vector @@ plainto_tsquery('english', :q)
        ORDER BY rank DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, {"q": q, "limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.get("/comments")
async def search_comments(
    q: str = Query(..., min_length=1),
    limit: int = 25,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT id::text, task_id::text, substr(body,1,200) AS preview,
               ts_rank(search_vector, plainto_tsquery('english', :q)) AS rank
        FROM comments
        WHERE search_vector @@ plainto_tsquery('english', :q)
        ORDER BY rank DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, {"q": q, "limit": limit})).mappings().all()
    return [dict(r) for r in rows]
