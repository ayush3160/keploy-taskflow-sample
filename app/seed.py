"""Seed script: populates the database with a realistic dataset.

Usage:
    python -m app.seed            # idempotent: skip if data exists
    python -m app.seed --reset    # truncate all tables and reseed
"""
from __future__ import annotations

import asyncio
import random
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone

from faker import Faker
from sqlalchemy import func, select, text

from .db import Base, SessionLocal, engine
from .models import (
    Activity,
    Comment,
    Organization,
    OrgMembership,
    Project,
    ProjectMember,
    Tag,
    Task,
    TaskTag,
    User,
)
from .security import hash_password

fake = Faker()
Faker.seed(42)
random.seed(42)

# Targets
N_USERS = 1000
N_ORGS = 50
N_PROJECTS = 200
N_TAGS = 500
N_TASKS = 10_000
N_COMMENTS = 30_000
N_ACTIVITIES = 5_000


async def already_seeded(session) -> bool:
    count = (await session.execute(select(func.count()).select_from(User))).scalar_one()
    return int(count) >= N_USERS


async def truncate_all(session):
    # ordering matters because of FKs; use cascade
    tables = [
        "activities",
        "audit_logs",
        "comment_reactions",
        "comments",
        "attachments",
        "task_watchers",
        "task_tags",
        "task_dependencies",
        "task_links",
        "tasks",
        "project_pins",
        "project_members",
        "projects",
        "tags",
        "org_invites",
        "org_memberships",
        "organizations",
        "notifications",
        "notification_settings",
        "webhook_deliveries",
        "webhooks",
        "api_keys",
        "settings",
        "feature_flags",
        "maintenance_mode",
        "password_reset_tokens",
        "refresh_tokens",
        "users",
    ]
    async with session.begin():
        await session.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))


def _rand_ts(days_back: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(
        days=random.randint(0, days_back),
        hours=random.randint(0, 23),
        minutes=random.randint(0, 59),
    )


async def seed_users(session) -> list[uuid.UUID]:
    print(f"seeding {N_USERS} users...", flush=True)
    demo = User(
        email="demo@taskflow.dev",
        username="demo",
        full_name="Demo User",
        password_hash=hash_password("demo1234"),
        is_admin=True,
        preferences={"theme": "dark", "density": "compact"},
    )
    session.add(demo)
    rows = []
    for i in range(N_USERS - 1):
        u = User(
            email=f"user{i}_{fake.unique.user_name()}@example.com",
            username=f"user{i}_{fake.user_name()[:20]}",
            full_name=fake.name(),
            password_hash=hash_password("password"),
            bio=fake.sentence(nb_words=10),
            timezone=random.choice(["UTC", "America/Los_Angeles", "Europe/London", "Asia/Kolkata"]),
            preferences={"theme": random.choice(["light", "dark"])},
            created_at=_rand_ts(365),
            is_admin=(i == 0),
        )
        rows.append(u)
    session.add_all(rows)
    await session.flush()
    ids = [demo.id] + [u.id for u in rows]
    return ids


async def seed_orgs(session, user_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    print(f"seeding {N_ORGS} orgs...", flush=True)
    orgs = []
    slugs = set()
    for i in range(N_ORGS):
        base = fake.unique.company().lower().replace(" ", "-").replace(",", "").replace(".", "")[:40]
        slug = f"{base}-{i}"
        while slug in slugs:
            slug = f"{base}-{i}-{secrets.token_hex(2)}"
        slugs.add(slug)
        o = Organization(
            slug=slug,
            name=fake.company(),
            description=fake.catch_phrase(),
            owner_id=random.choice(user_ids),
            plan=random.choice(["free", "pro", "enterprise"]),
            settings={"theme": random.choice(["light", "dark"]), "features": {"ai": random.random() > 0.5}},
            created_at=_rand_ts(700),
        )
        orgs.append(o)
    session.add_all(orgs)
    await session.flush()
    org_ids = [o.id for o in orgs]
    # memberships: every user in ~3 orgs
    memberships = []
    seen = set()
    for u in user_ids:
        for o in random.sample(org_ids, k=min(3, len(org_ids))):
            if (o, u) in seen:
                continue
            seen.add((o, u))
            memberships.append(OrgMembership(org_id=o, user_id=u, role=random.choice(["member", "admin"])))
    # batch insert
    BATCH = 1000
    for i in range(0, len(memberships), BATCH):
        session.add_all(memberships[i : i + BATCH])
        await session.flush()
    return org_ids


async def seed_tags(session, org_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    print(f"seeding {N_TAGS} tags...", flush=True)
    tags = []
    seen = set()
    i = 0
    while len(tags) < N_TAGS and i < N_TAGS * 3:
        i += 1
        org = random.choice(org_ids)
        name = fake.word() + "-" + secrets.token_hex(2)
        if (org, name) in seen:
            continue
        seen.add((org, name))
        tags.append(
            Tag(
                org_id=org,
                name=name,
                color=fake.hex_color(),
                description=fake.sentence(nb_words=5),
            )
        )
    session.add_all(tags)
    await session.flush()
    return [t.id for t in tags]


async def seed_projects(session, org_ids: list[uuid.UUID], user_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    print(f"seeding {N_PROJECTS} projects...", flush=True)
    projects = []
    for i in range(N_PROJECTS):
        p = Project(
            org_id=random.choice(org_ids),
            key=f"PRJ{i:04d}",
            name=fake.bs().title()[:80],
            description=fake.paragraph(nb_sentences=3),
            color=fake.hex_color(),
            visibility=random.choice(["private", "internal", "public"]),
            lead_id=random.choice(user_ids),
            labels=random.sample(["backend", "frontend", "infra", "ml", "ops", "design"], k=random.randint(1, 3)),
            metadata_json={"sprint_length_days": random.choice([7, 14, 21])},
            created_at=_rand_ts(600),
        )
        projects.append(p)
    session.add_all(projects)
    await session.flush()
    project_ids = [p.id for p in projects]
    # project members: each project has 3-10 members
    pms = []
    for pid in project_ids:
        for u in random.sample(user_ids, k=random.randint(3, 10)):
            pms.append(ProjectMember(project_id=pid, user_id=u, role=random.choice(["lead", "contributor"])))
    BATCH = 1000
    for i in range(0, len(pms), BATCH):
        session.add_all(pms[i : i + BATCH])
        await session.flush()
    # refresh tsvector for projects
    await session.execute(
        text(
            "UPDATE projects SET search_vector = to_tsvector('english', coalesce(name,'') || ' ' || coalesce(description,''))"
        )
    )
    return project_ids


async def seed_tasks(session, project_ids: list[uuid.UUID], user_ids: list[uuid.UUID], tag_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    print(f"seeding {N_TASKS} tasks...", flush=True)
    # counter per-project to assign incremental numbers
    per_project_num: dict[uuid.UUID, int] = {pid: 0 for pid in project_ids}
    tasks = []
    for i in range(N_TASKS):
        pid = random.choice(project_ids)
        per_project_num[pid] += 1
        status = random.choices(
            ["open", "in_progress", "completed", "cancelled"],
            weights=[0.4, 0.2, 0.35, 0.05],
        )[0]
        created = _rand_ts(400)
        completed_at = None
        started_at = None
        if status in ("in_progress", "completed"):
            started_at = created + timedelta(hours=random.randint(1, 72))
        if status == "completed":
            completed_at = (started_at or created) + timedelta(hours=random.randint(1, 500))
        t = Task(
            project_id=pid,
            number=per_project_num[pid],
            title=fake.sentence(nb_words=random.randint(4, 9))[:250],
            description=fake.paragraph(nb_sentences=random.randint(1, 4)),
            status=status,
            priority=random.choice(["low", "medium", "high", "urgent"]),
            type=random.choice(["task", "bug", "story", "epic"]),
            assignee_id=random.choice(user_ids) if random.random() > 0.1 else None,
            reporter_id=random.choice(user_ids),
            estimate_hours=random.choice([None, 1, 2, 4, 8, 16]),
            spent_hours=random.choice([None, 0.5, 1, 2, 5]),
            story_points=random.choice([None, 1, 2, 3, 5, 8]),
            due_at=created + timedelta(days=random.randint(3, 60)),
            started_at=started_at,
            completed_at=completed_at,
            labels=random.sample(["p0", "p1", "bug", "feature", "tech-debt"], k=random.randint(0, 3)),
            metadata_json={"env": random.choice(["prod", "staging", "dev"])},
            created_at=created,
        )
        tasks.append(t)
    # batch insert
    BATCH = 1000
    for i in range(0, len(tasks), BATCH):
        session.add_all(tasks[i : i + BATCH])
        await session.flush()
        print(f"  tasks: {min(i+BATCH, len(tasks))}/{len(tasks)}", flush=True)
    task_ids = [t.id for t in tasks]

    # tag a subset of tasks
    print("  tagging tasks...", flush=True)
    pairs = set()
    rows = []
    for _ in range(N_TASKS):
        t = random.choice(task_ids)
        g = random.choice(tag_ids)
        if (t, g) in pairs:
            continue
        pairs.add((t, g))
        rows.append(TaskTag(task_id=t, tag_id=g))
    for i in range(0, len(rows), 1000):
        session.add_all(rows[i : i + 1000])
        await session.flush()

    # refresh tsvector
    print("  refreshing task tsvector...", flush=True)
    await session.execute(
        text(
            "UPDATE tasks SET search_vector = to_tsvector('english', coalesce(title,'') || ' ' || coalesce(description,''))"
        )
    )
    return task_ids


async def seed_comments(session, task_ids: list[uuid.UUID], user_ids: list[uuid.UUID]):
    print(f"seeding {N_COMMENTS} comments...", flush=True)
    comments = []
    for _ in range(N_COMMENTS):
        comments.append(
            Comment(
                task_id=random.choice(task_ids),
                author_id=random.choice(user_ids),
                body=fake.paragraph(nb_sentences=random.randint(1, 3)),
                is_edited=random.random() < 0.1,
                created_at=_rand_ts(365),
            )
        )
    BATCH = 2000
    for i in range(0, len(comments), BATCH):
        session.add_all(comments[i : i + BATCH])
        await session.flush()
        print(f"  comments: {min(i+BATCH, len(comments))}/{len(comments)}", flush=True)

    print("  refreshing comment tsvector...", flush=True)
    await session.execute(
        text("UPDATE comments SET search_vector = to_tsvector('english', coalesce(body,''))")
    )


async def seed_activities(session, project_ids, task_ids, user_ids, org_ids):
    print(f"seeding {N_ACTIVITIES} activities...", flush=True)
    acts = []
    for _ in range(N_ACTIVITIES):
        kind = random.choice(
            ["task.created", "task.updated", "task.completed", "comment.added", "project.updated"]
        )
        acts.append(
            Activity(
                org_id=random.choice(org_ids),
                project_id=random.choice(project_ids),
                task_id=random.choice(task_ids),
                user_id=random.choice(user_ids),
                kind=kind,
                payload={"note": fake.sentence(nb_words=6)},
                created_at=_rand_ts(180),
            )
        )
    BATCH = 2000
    for i in range(0, len(acts), BATCH):
        session.add_all(acts[i : i + BATCH])
        await session.flush()


async def main():
    reset = "--reset" in sys.argv
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as session:
        if reset:
            print("resetting database...", flush=True)
            await truncate_all(session)
        else:
            seeded = await already_seeded(session)
            # pre-check transaction rolled back so we can open a fresh one
            await session.rollback()
            if seeded:
                print("database already seeded, skipping. pass --reset to force.", flush=True)
                return

        async with session.begin():
            user_ids = await seed_users(session)
            org_ids = await seed_orgs(session, user_ids)
            tag_ids = await seed_tags(session, org_ids)
            project_ids = await seed_projects(session, org_ids, user_ids)
            task_ids = await seed_tasks(session, project_ids, user_ids, tag_ids)
            await seed_comments(session, task_ids, user_ids)
            await seed_activities(session, project_ids, task_ids, user_ids, org_ids)
        print("done.", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
