from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from .config import settings
from .db import Base, engine
from .routers import (
    activity,
    admin,
    analytics,
    api_keys,
    attachments,
    auth,
    comments,
    memberships,
    notifications,
    orgs,
    projects,
    search,
    settings as settings_router,
    tags,
    tasks,
    users,
    webhooks,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create schema + pgcrypto extension (for gen_random_uuid())
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)


@app.get("/health", tags=["health"])
async def health() -> dict:
    return {"status": "ok", "service": settings.app_name}


@app.get("/ready", tags=["health"])
async def ready() -> dict:
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return {"status": "ready"}


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(orgs.router)
app.include_router(memberships.router)
app.include_router(projects.router)
app.include_router(tasks.router)
app.include_router(comments.router)
app.include_router(tags.router)
app.include_router(attachments.router)
app.include_router(notifications.router)
app.include_router(activity.router)
app.include_router(search.router)
app.include_router(analytics.router)
app.include_router(webhooks.router)
app.include_router(api_keys.router)
app.include_router(settings_router.router)
app.include_router(admin.router)
