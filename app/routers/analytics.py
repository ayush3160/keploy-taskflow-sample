from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Project, Task, User
from ..security import get_current_user

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview")
async def overview(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT
            (SELECT count(*) FROM users) AS users,
            (SELECT count(*) FROM organizations) AS orgs,
            (SELECT count(*) FROM projects) AS projects,
            (SELECT count(*) FROM tasks) AS tasks,
            (SELECT count(*) FROM comments) AS comments
        """
    )
    row = (await session.execute(sql)).mappings().one()
    return {k: int(v) for k, v in row.items()}


@router.get("/by-status")
async def by_status(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = (
        await session.execute(
            select(Task.status, func.count()).group_by(Task.status)
        )
    ).all()
    return {s: int(c) for s, c in rows}


@router.get("/by-assignee")
async def by_assignee(
    limit: int = 25,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT u.id::text AS user_id, u.username, count(t.id) AS task_count
        FROM tasks t
        JOIN users u ON u.id = t.assignee_id
        GROUP BY u.id, u.username
        ORDER BY task_count DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, {"limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.get("/completion-rate")
async def completion_rate(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT
            count(*) FILTER (WHERE status = 'completed')::float / NULLIF(count(*),0) AS rate,
            count(*) AS total,
            count(*) FILTER (WHERE status = 'completed') AS completed
        FROM tasks
        """
    )
    row = (await session.execute(sql)).mappings().one()
    return {
        "rate": float(row["rate"] or 0),
        "total": int(row["total"] or 0),
        "completed": int(row["completed"] or 0),
    }


@router.get("/velocity")
async def velocity(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    # window function: completed tasks per week, 7-day rolling
    sql = text(
        """
        WITH weekly AS (
            SELECT date_trunc('week', completed_at) AS wk, count(*) AS completed
            FROM tasks
            WHERE completed_at IS NOT NULL
            GROUP BY 1
        )
        SELECT wk::date AS week, completed,
               avg(completed) OVER (ORDER BY wk ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS rolling_avg
        FROM weekly
        ORDER BY wk DESC
        LIMIT 12
        """
    )
    rows = (await session.execute(sql)).mappings().all()
    return [
        {"week": r["week"].isoformat(), "completed": int(r["completed"]), "rolling_avg": float(r["rolling_avg"] or 0)}
        for r in rows
    ]


@router.get("/burndown/{project_id}")
async def burndown(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    # CTE-based burndown
    sql = text(
        """
        WITH daily_new AS (
            SELECT date_trunc('day', created_at)::date AS d, count(*) AS n
            FROM tasks WHERE project_id = :pid
            GROUP BY 1
        ),
        daily_done AS (
            SELECT date_trunc('day', completed_at)::date AS d, count(*) AS n
            FROM tasks WHERE project_id = :pid AND completed_at IS NOT NULL
            GROUP BY 1
        ),
        days AS (
            SELECT d FROM daily_new
            UNION
            SELECT d FROM daily_done
        )
        SELECT d AS day,
               coalesce((SELECT n FROM daily_new WHERE daily_new.d = days.d),0) AS created,
               coalesce((SELECT n FROM daily_done WHERE daily_done.d = days.d),0) AS completed
        FROM days
        ORDER BY d DESC
        LIMIT 30
        """
    )
    rows = (await session.execute(sql, {"pid": project_id})).mappings().all()
    return [
        {"day": r["day"].isoformat(), "created": int(r["created"]), "completed": int(r["completed"])}
        for r in rows
    ]


@router.get("/time-tracking")
async def time_tracking(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT
            sum(coalesce(estimate_hours,0)) AS total_estimate,
            sum(coalesce(spent_hours,0)) AS total_spent,
            avg(coalesce(spent_hours,0)) AS avg_spent,
            count(*) FILTER (WHERE spent_hours IS NOT NULL) AS logged_tasks
        FROM tasks
        """
    )
    row = (await session.execute(sql)).mappings().one()
    return {
        "total_estimate": float(row["total_estimate"] or 0),
        "total_spent": float(row["total_spent"] or 0),
        "avg_spent": float(row["avg_spent"] or 0),
        "logged_tasks": int(row["logged_tasks"] or 0),
    }


@router.get("/leaderboard")
async def leaderboard(
    limit: int = 10,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    # window function: RANK() OVER completed count
    sql = text(
        """
        SELECT user_id::text, username, completed,
               RANK() OVER (ORDER BY completed DESC) AS rank
        FROM (
            SELECT u.id AS user_id, u.username, count(t.id) AS completed
            FROM users u
            LEFT JOIN tasks t ON t.assignee_id = u.id AND t.status = 'completed'
            GROUP BY u.id, u.username
        ) sub
        ORDER BY completed DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, {"limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.get("/project-health/{project_id}")
async def project_health(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT
            count(*) AS total,
            count(*) FILTER (WHERE status='open') AS open_,
            count(*) FILTER (WHERE status='in_progress') AS in_progress,
            count(*) FILTER (WHERE status='completed') AS completed,
            count(*) FILTER (WHERE status='cancelled') AS cancelled,
            count(*) FILTER (WHERE due_at < now() AND status != 'completed') AS overdue
        FROM tasks
        WHERE project_id = :pid
        """
    )
    row = (await session.execute(sql, {"pid": project_id})).mappings().one()
    return {k: int(v or 0) for k, v in row.items()}


@router.get("/org-breakdown/{org_id}")
async def org_breakdown(
    org_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(get_current_user),
):
    sql = text(
        """
        SELECT p.id::text AS project_id, p.name,
               count(t.id) AS tasks,
               count(t.id) FILTER (WHERE t.status = 'completed') AS completed,
               sum(coalesce(t.estimate_hours,0)) AS estimated
        FROM projects p
        LEFT JOIN tasks t ON t.project_id = p.id
        WHERE p.org_id = :oid
        GROUP BY p.id, p.name
        ORDER BY tasks DESC
        LIMIT 50
        """
    )
    rows = (await session.execute(sql, {"oid": org_id})).mappings().all()
    return [
        {
            "project_id": r["project_id"],
            "name": r["name"],
            "tasks": int(r["tasks"] or 0),
            "completed": int(r["completed"] or 0),
            "estimated": float(r["estimated"] or 0),
        }
        for r in rows
    ]
