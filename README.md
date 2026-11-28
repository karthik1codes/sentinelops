# SentinelOps

Secure, evidence-backed autonomous SRE investigation platform. Specialized
LangGraph agents correlate metrics, logs, traces and GitHub activity — but
**every MCP tool call goes through AgntID**. SentinelOps never invents data and
never presents a discovered or approved tool as working unless a real
invocation succeeded.

> **Status:** the FastAPI backend, LangGraph workflow, seven agents, AgntID
> adapter, REST/SSE API and Next.js dashboard are implemented and buildable.
> This deployment's AgntID runtime currently has a broken Grafana datasource
> tool and an intermittently timing-out intent engine; see
> [docs/troubleshooting.md](docs/troubleshooting.md).

---

## Architecture

```
Next.js dashboard (localhost:3000)
        |  X-API-Key + SSE progress
        v
FastAPI backend (localhost:8001)
        |  InvestigationService -> LangGraph StateGraph
        v
7 specialist agents (orchestrator, metrics, logs, tracing, GitHub,
                     incident analyst, remediation planner)
        |
        v
AgntID MCP runtime  <-- MANDATORY policy + approval gate (localhost:8082/mcp)
        |
        +-- Grafana MCP (metrics / logs / dashboards)
        +-- GitHub MCP (read-only)
        +-- other approved MCP servers
```

Daytona is an optional isolated diagnostic sandbox. Tempo is optional.

**Three independent facts**, reported separately everywhere:
`discovered` (MCP listed it) → `approved` (operator allowed it) →
`invocation_confirmed` (a real call succeeded). A healthy handshake proves none
of them.

---

## Prerequisites (Windows)

- Windows 10/11 with **Docker Desktop** running
- Python 3.11+ (3.13 works)
- Node.js 20+ and npm
- Git

All commands below are **Windows CMD** syntax.

---

## Setup — exact Windows CMD steps

### 1. Create the Python environment

```cmd
cd E:\sentinelops
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Configure environment (placeholders only)

```cmd
copy .env.example .env
```

Edit `.env` with a text editor. Do **not** commit it. At minimum set:

```ini
DATABASE_URL=postgresql+psycopg://sentinelops:sentinelops@localhost:5432/sentinelops
AGNTID_MCP_URL=http://localhost:8082/mcp
AGNTID_RUNTIME_URL=http://localhost:8080
SENTINELOPS_API_KEYS=local-dev-key:admin,local-viewer-key:viewer
```

`AGNTID_APPROVED_TOOLS` mirrors the tools an operator approved in the AgntID
policy UI. Leave it empty to fail closed for protected tools.

> The upstream Grafana service-account token belongs to the **Grafana MCP
> server**, not to SentinelOps. Do not paste it into Python files.

### 3. Start PostgreSQL and apply migrations

```cmd
docker compose up -d postgres
alembic upgrade head
```

Tables are created **only** by Alembic; the application never runs `create_all`.

#### Understanding and verifying `DATABASE_URL`

The format is:

```ini
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE
```

With the shipped `docker-compose.yml`, `HOST` is `localhost` when Python runs on
your Windows host, and `postgres` when the backend runs inside Compose (Compose
overrides the URL for the backend automatically — do not change that line).

The Compose defaults are user `sentinelops`, password `sentinelops`, database
`sentinelops`, so the working value is:

```ini
DATABASE_URL=postgresql+psycopg://sentinelops:sentinelops@localhost:5432/sentinelops
```

`YOUR_USER`, `YOUR_PASSWORD` and `YOUR_DATABASE` are placeholders — replace all
three in `.env` with the same values you give PostgreSQL. To use different
credentials, edit both `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` in
`docker-compose.yml` and `DATABASE_URL` in `.env`, then recreate the volume:

```cmd
docker compose down -v
docker compose up -d postgres
```

Verify the link step by step (Windows CMD):

```cmd
docker compose ps postgres
docker compose exec postgres pg_isready -U sentinelops -d sentinelops
docker compose exec postgres psql -U sentinelops -d sentinelops -c "SELECT 1;"
set PYTHONPATH=.
python scripts\check_database.py
```

`check_database.py` prints the URL with the password masked, runs `SELECT 1`,
and confirms all six tables and the Alembic revision exist. If it reports a
missing revision, run `alembic upgrade head`. Finally, with the backend running:

```cmd
curl http://127.0.0.1:8001/health
```

`"database":"connected"` confirms the application is using the same URL.

Common failures: `ConnectionRefusedError` (container not up / port conflict),
`password authentication failed` (mismatch between Compose env and `.env`),
`No module named psycopg` (`pip install -r requirements.txt`), and URL-encoded
special characters (percent-encode `@`, `/`, `:` in a password).

### 4. Start the AgntID runtime (if not already running)

```cmd
cd E:\sentinelops\agntid-runtime
docker compose up -d
cd E:\sentinelops
```

Verify: `curl http://localhost:8080/ready`

### 5. Start the backend

```cmd
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Open <http://127.0.0.1:8001/docs> for the interactive API.

### 6. Start the frontend (second CMD window)

```cmd
cd E:\sentinelops\frontend
npm install
npm run dev
```

Open <http://localhost:3000>. In **Settings**, enter the demo API key
(`local-dev-key`) so the browser can authenticate.

### 7. No-Docker verification fallback (this environment)

If the Docker registry is unavailable, run Alembic and the API against a local
SQLite file. This is for verification only — PostgreSQL remains the production
target.

```cmd
cd E:\sentinelops
set DATABASE_URL=sqlite:///./dev_verify.db
alembic upgrade head
set SENTINELOPS_API_KEYS=local-dev-key:admin,local-viewer-key:viewer
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Environment variables set with `set` apply to that CMD window only. Keep the
frontend running in a second window as shown in step 6.

### 8. Whole stack in containers (alternative)

```cmd
copy .env.example .env
docker compose up --build -d
docker compose logs -f backend
```

---

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Public liveness, DB status, version |
| GET | `/api/v1/integrations/status` | Three-state status per integration |
| GET | `/api/v1/agents` | Seven agents, allowlists, last execution |
| GET | `/api/v1/investigations` | Investigation history |
| POST | `/api/v1/investigations` | Start an investigation (202) |
| GET | `/api/v1/investigations/{id}` | Detail + final report |
| GET | `/api/v1/investigations/{id}/timeline` | Evidence-derived timeline |
| GET | `/api/v1/investigations/{id}/evidence` | Evidence items |
| GET | `/api/v1/investigations/{id}/agents` | Agent findings |
| POST | `/api/v1/investigations/{id}/cancel` | Request cancellation |
| GET | `/api/v1/investigations/{id}/stream?api_key=…` | SSE progress |
| POST | `/api/v1/remediations/{id}/approve` | Record approval; **never executes** |

Errors always use `{"error": {"code", "message", "timestamp", "details?"}}`.

---

## Diagnostics (Windows CMD)

```cmd
set PYTHONPATH=.
python scripts\check_connections.py
python scripts\check_database.py
python scripts\test_agntid.py
python scripts\test_grafana_tools.py
```

Live integration tests are opt-in:

```cmd
set SENTINELOPS_LIVE_TESTS=1
python -m pytest tests\integration -m integration -s
```

Skipped tests are reported as skipped — never as passed.

---

## Tests

```cmd
python -m pytest
npm run build
```

Backend unit tests use a temporary SQLite database and mocked MCP sessions.
Mocks are isolated to tests and are never shown as live results.

---

## Security model

- API key auth (`X-API-Key`) with `viewer` / `analyst` / `admin` roles and rate limiting.
- All secrets from environment variables; regex redaction in logs and errors.
- Read-only GitHub defaults; write-capable tools denied by the registry.
- Retrieved logs/issues/PRs/dashboard text is wrapped as untrusted evidence.
- Remediation is recommendation-only; approval records a decision and executes nothing.
- Bounded retries/timeouts, recursion limit and cancellation in the graph.

See [docs/security.md](docs/security.md).

---

## Documentation

- [Architecture](docs/architecture.md)
- [Agents](docs/agents.md)
- [Integrations](docs/integrations.md)
- [Security](docs/security.md)
- [Troubleshooting and known AgntID failure](docs/troubleshooting.md)
