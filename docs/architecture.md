# UrbanMind backend architecture

UrbanMind runs as a modular monolith. Next.js forwards browser requests to the FastAPI process. The monitoring process uses the same application services and PostgreSQL database with PostGIS and pgvector. Docker Compose supplies the local database.

```text
backend/
├── main.py                      # Existing Uvicorn entry point
├── monitoring_worker.py         # Existing monitoring command
├── src/
│   ├── main.py                  # FastAPI app factory and dependency wiring
│   ├── config/                  # Environment loading and account settings
│   ├── db/                      # SQLAlchemy engine factories
│   ├── routes/                  # URL, method and response declarations
│   ├── controllers/             # Account, report, Copilot and other multi-step HTTP handlers
│   ├── services/                # Domain rules and workflow operations
│   │   ├── authentication/      # Credentials, challenges and sessions
│   │   ├── authorization/       # Legacy reporting token primitives
│   │   ├── documents/           # PDF indexing, retrieval and administration
│   │   ├── environment/         # Current weather and station reading caches
│   │   ├── forecasting/        # Forecast validation and provenance
│   │   ├── gis/                 # Geospatial feature presentation
│   │   ├── ingestion/           # Source registration, extraction and review
│   │   ├── maintenance/         # Work orders and isolated scenario snapshots
│   │   ├── monitoring/          # Anomaly checks, evidence and alert rules
│   │   ├── notifications/       # Account mail enqueueing and delivery policy
│   │   ├── reporting/           # Submission, duplicate evidence and priority
│   │   └── storage/             # Photo normalization and limits
│   ├── agents/                  # LangGraph, nodes, state, tools and conversation policy
│   ├── models/                  # Internal account, conversation and observation records
│   ├── schemas/                 # Pydantic API and provider contracts
│   ├── repositories/            # Parameterized SQL, including PostGIS queries
│   ├── middleware/              # Request IDs, security headers and account caching
│   ├── dependencies/            # FastAPI authentication and response policies
│   ├── integrations/            # Gemini, Brevo, Google, OpenAQ, Open-Meteo and Cloudinary
│   ├── exceptions/              # Shared error handlers and provider exceptions
│   ├── workers/                 # Scheduling, process-level locking and job wiring
│   └── utils/                   # Shared language, URL and HTTP primitives
├── migrations/                  # Alembic revision history
└── tests/                       # Unit and PostgreSQL-backed regressions
scripts/                         # Local startup and operator commands
```

The FastAPI factory creates process-scoped dependencies and registers routers. Controllers handle HTTP-specific inputs, permissions, and responses for multi-step endpoints. Services apply domain rules and coordinate work. Repository functions operate on shared connections and reuse the caller’s transaction for coupled changes such as incident review, maintenance events, or queue delivery. Small read-only endpoints can call repositories directly.

Copilot uses the graph in `agents/workflow.py` and the operations in `agents/nodes.py`. It uses typed tools and the same domain and repository code as the rest of the application. Its controller owns HTTP streaming and authorization, and conversation SQL resides alongside the other repositories. The monitoring worker retains its PostgreSQL advisory lock and calls domain jobs using its own connection pool.

Alembic owns PostgreSQL table definitions. The application’s models package holds in-process records. The worker owns its advisory lock, and services retain explicit transaction isolation and timeouts where their workflows need them.

## Local startup

Run from the repository root. Reuse the existing Git-ignored `.env` and project virtual environment. Explicit process settings retain precedence over the root file.

```powershell
docker compose --env-file .env up -d --wait db
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\scripts\start_local_api.ps1
```

In a separate terminal, start the dedicated worker.

```powershell
.\.venv\Scripts\python.exe -m backend.monitoring_worker
```

Start Next.js from another terminal using `npm.cmd --prefix frontend run dev -- --hostname 127.0.0.1 --port 3000`. The API defaults to port 8000. The supported Uvicorn target remains `backend.main:create_app --factory`, which delegates to `backend.src.main:create_app`. The worker compatibility module delegates to `backend.src.workers.monitoring` and supports the existing `--once` and `--check-config` options.

For regression checks, run `python -m scripts.with_config pytest -q backend/tests` against the local pilot database using the project Python. The test suite creates isolated schemas for workflow writes. See the [API contracts](api_contracts.md) and [configuration and startup instructions](../readme.md).
