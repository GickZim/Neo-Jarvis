# NEO JARVIS

NEO JARVIS is an independent, multi-business AI operations platform. Its first workspaces are NeoTech and NeoCoaching. The system should automate approved routine work while keeping the owner in control of consequential decisions.

## Current status

Milestones 1 to 3 are built: backend foundation; owner login, workspaces and permissions; and the AI layer (provider interface, tool registry, orchestrator and run endpoints with two read-only tools). No CRM features, messaging, integrations, background workers or frontend screens are included yet.

### CRM (Milestone 4, part A)

Prospects, contacts, activities and pipeline stages under `/api/v1/workspaces/{workspace_id}/`. Leads are scored with the SRS weights and probable duplicates are flagged, never merged. A source is required for every prospect. It is sent inside the create request because the API Specification has no lead-source endpoint. Web discovery and campaigns are not built yet.

### Prospect discovery (Milestone 4, part B)

Set `TAVILY_API_KEY` in `backend/.env`, then call the AI run endpoint:

```json
{"task_type": "research_prospects", "input": {"industry": "construction", "city": "Bulawayo", "max_results": 5}}
```

It returns candidates with source links and duplicate warnings. Pages that look like directories are marked `"page_type": "directory"`, listed last and given no `suggested_prospect`. The check is a rule of thumb and names come from page titles, so confirm both. Nothing is saved until you check a candidate and send its `suggested_prospect` to `POST /prospects`. Campaign drafts are not built yet.

### AI setup

Copy the `AI_*` lines from `backend/.env.example` into `backend/.env` and set `AI_API_KEY`. Then call `POST /api/v1/workspaces/{workspace_id}/ai/runs`:

```json
{"task_type": "assistant_chat", "input": {"message": "What do you know about this business?"}}
```

Free tiers may use prompts and replies to improve the vendor's products, so do not send client or confidential data through one.

Known gaps: runs are synchronous, there is no conversation memory, and tools that need approval are refused.

### First-time owner setup (from `backend/`, after `alembic upgrade head`)

```bash
python -m app.cli create-owner --email you@example.com --name "Your Name"
python -m app.cli create-workspace --owner you@example.com --slug neotech --name NeoTech --type technology
python -m app.cli create-workspace --owner you@example.com --slug neocoaching --name NeoCoaching --type coaching
```

`python -m app.cli set-password --email you@example.com` resets a password and ends all sessions.

### Tests against PostgreSQL

The test database is wiped on every test, so its name must end in `_test`.

```bash
docker compose -f ../infra/docker-compose.yml exec db createdb -U neo_jarvis neo_jarvis_test
TEST_DATABASE_URL=postgresql+psycopg://neo_jarvis:change-me@localhost:5433/neo_jarvis_test pytest
```

### Known gaps against the design documents

- PostgreSQL Row-Level Security is not enabled yet; isolation is enforced in the application.
- `POST /auth/login`, `users.password_hash` and `user_sessions` are not listed in the v1.0 documents.
- Workspaces are created from the command line because the API Specification has no create endpoint.
- Audit events were brought forward; they are append-only by application convention only.

The four approved v1.0 design documents are in `docs/`:
1. Software Requirements Specification (SRS)
2. Software Architecture Document (SAD)
3. Database Design Specification (DDS)
4. API Specification

## Technical direction

- Backend: Python, FastAPI, Pydantic
- Database: PostgreSQL
- ORM: SQLAlchemy 2.x
- Migrations: Alembic
- Background work: introduce a queue only when the first asynchronous workflow requires it
- Frontend: decide and scaffold after backend foundation, using TypeScript/Next.js unless the owner changes the decision
- Development environment: Windows + WSL Ubuntu
- Local database: Docker Compose

## Backend setup (WSL Ubuntu)

From the repository directory in WSL:

```bash
cd /mnt/c/Users/'Wandile Neo'/Documents/Projects/NEO-JARVIS-Codex-Workspace/backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
cp .env.example .env
```

The `.env` file is local configuration and is ignored by Git. The checked-in `.env.example` contains a placeholder local database password. PostgreSQL is exposed on host port `5433` to avoid the common conflict with another local PostgreSQL service. Change the local Compose password and matching `DATABASE_URL` in `.env` if needed.

Start PostgreSQL from the repository root:

```bash
cd ..
docker compose -f infra/docker-compose.yml up -d db
```

Apply migrations and run tests:

```bash
cd backend
alembic upgrade head
pytest
```

The PostgreSQL connectivity test runs when `TEST_DATABASE_URL` is set; otherwise pytest reports it as skipped. Health readiness uses an isolated SQLite test database, so it can run without PostgreSQL.

Run the API locally:

```bash
uvicorn app.main:app --reload
```

Check `http://127.0.0.1:8000/api/v1/health` for process liveness and `http://127.0.0.1:8000/api/v1/health/ready` for database readiness. FastAPI's development API docs are at `http://127.0.0.1:8000/docs`.

Stop the local database from the repository root:

```bash
docker compose -f infra/docker-compose.yml down
```


