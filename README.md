# keploy-taskflow-sample

A production-shaped FastAPI + SQLAlchemy (async) + asyncpg + PostgreSQL application used as a heavy test target for the keploy Postgres recorder.

It models a task/project management platform (Linear/Jira-ish): users, orgs, projects, tasks, comments, tags, attachments, notifications, activity feeds, webhooks, API keys, settings, admin/feature flags.

## Stack

- Python 3.13
- FastAPI 0.136
- Uvicorn 0.45
- SQLAlchemy 2.0 (async)
- asyncpg 0.31
- Pydantic 2.13
- Postgres 15

## Bring up

```bash
docker compose up -d --build
# wait for both services; healthcheck gates the api on postgres
curl -s http://127.0.0.1:8080/health
```

## Seed the database

```bash
# idempotent: no-op if users table already holds >= 1k rows
docker compose run --rm seed

# force truncate + reseed
docker compose run --rm seed python -m app.seed --reset
```

Seed produces (approx):

- 1000 users (incl. demo admin `demo@taskflow.dev` / password `demo1234`)
- 50 organizations with cross-membership
- 500 tags
- 200 projects with 3-10 members each
- 10000 tasks with per-project incrementing numbers, realistic statuses, labels, due dates, tsvector populated
- ~10000 task-tag pairs
- 30000 comments with tsvector populated
- 5000 activity entries

## Smoke test

```bash
bash test.sh
# honors BASE env var:
BASE=http://localhost:8080 bash test.sh
```

Hits ~30 routes across every domain. Fails on any 5xx.

## Route count

```bash
curl -s http://127.0.0.1:8080/openapi.json | \
  python3 -c 'import json,sys; d=json.load(sys.stdin); print(sum(len(v) for v in d["paths"].values()))'
```

## Interesting Postgres workloads

| Feature | Where |
|---|---|
| Explicit transactions / `async with session.begin()` | every write route in `app/routers/` |
| `SET TRANSACTION ISOLATION LEVEL READ COMMITTED` + `SELECT ... FOR UPDATE` | `app/routers/tasks.py::_state_transition` (start/complete/reopen/cancel) |
| JSONB columns (settings, metadata, payload, preferences) | `User.preferences`, `Project.metadata_json`, `Task.metadata_json`, `Activity.payload`, `Notification.payload`, `Setting.value`, `FeatureFlag.config`, `Webhook.metadata_json` |
| Text arrays | `Project.labels`, `Task.labels`, `NotificationSetting.muted_kinds`, `ApiKey.scopes`, `Webhook.events` |
| tsvector + GIN + `ts_rank` | `tasks.search_vector`, `projects.search_vector`, `comments.search_vector`; `app/routers/search.py`, `app/routers/tasks.py::search_tasks`, `app/routers/comments.py::search_comments` |
| CTEs | `app/routers/analytics.py::burndown`, `velocity` |
| Window functions | `analytics.velocity` (rolling avg), `analytics.leaderboard` (RANK) |
| Bulk `UPDATE ... RETURNING` | `routers/tasks.py::bulk_update`, `bulk_assign`, `bulk_delete` |
| `INSERT ... ON CONFLICT DO UPDATE` (upsert) | `routers/tags.py::create_tag`, `routers/settings.py::set_setting`, `routers/admin.py::upsert_flag` |
| 3-5 table joins | `routers/orgs.py::list_members`, `routers/analytics.py::by-assignee`, `org-breakdown` |
| Aggregates / group-by | `analytics.by_status`, `project_stats`, `overview`, `completion_rate`, `time_tracking` |

## Auth

- Optional JWT via `Authorization: Bearer ...` (issued by `/auth/signup`, `/auth/login`)
- Or API keys via `X-API-Key: ...`
- Or a demo fallback: if neither is supplied, the request resolves to `demo@taskflow.dev` if it exists. This keeps the smoke test simple; for real use disable the fallback in `app/security.py::get_current_user`.

## Keploy record & replay

```bash
# bring postgres up and seed (keploy will reuse the running postgres via the compose project)
docker compose up -d postgres
docker compose --profile seed run --rm seed

# record — generates keploy/test-set-0/{tests,mocks.yaml}
sudo -E env PATH="$PATH" keploy record -c "docker compose up api"
# in another shell, drive traffic, then Ctrl+C the recorder
bash test.sh

# replay
sudo -E env PATH="$PATH" keploy test -c "docker compose up api"
```

Notes:
- Do not pass `--no-deps` — the generated `docker-compose-tmp.yaml` injects a `keploy-agent` service that `api` joins via `network_mode: service:keploy-agent`, and `--no-deps` blocks it from starting.
- Keploy regenerates `docker-compose-tmp.yaml` on each run; safe to delete between runs.

## Teardown

```bash
docker compose down -v
```
