# NexusLLM

**A resilient, multi-provider LLM gateway with intelligent routing, deadline-aware fallbacks, Redis caching, and a developer observability console.**

NexusLLM provides a unified FastAPI interface for Gemini and Groq. Rather than calling each model API directly, a client sends a request to the gateway, which manages provider selection, retries, circuit breaker state, caching and request telemetry.

The project is a locally verified, full-stack MVP focused on LLM infrastructure and reliability engineering. It is not a hosted production service or a model-training project.

## Features

- **Unified LLM API:** asynchronous provider adapters and a normalized request/response contract.
- **Smart routing:** automatic provider selection, explicit provider preference, and prioritization of eligible recovery probes.
- **Resilient fallback:** retry eligibility checks, circuit breaker state, per-attempt timeouts, and a shared gateway deadline with time reserved for another provider.
- **Redis:** response caching with TTL and request rate limiting.
- **PostgreSQL:** persistent gateway request metadata and historical analytics, using SQLAlchemy and Alembic.
- **Observability:** live circuit and provider metrics, history, latency trends, cache statistics and estimated token costs.
- **Developer console:** seven React pages, shared navigation, SVG routing visualization, and persistent Light, Dark and System themes.
- **Read-only configuration:** a deliberately allowlisted endpoint exposes runtime settings without provider keys, database credentials or connection URLs.

## Architecture

```mermaid
flowchart LR
    User["Client / developer console"] --> API["FastAPI"]

    API --> Chat["Chat API"]
    Chat --> Redis[("Redis: cache / rate limit")]
    Chat --> Gateway["Async gateway service"]
    Gateway --> Routing["Routing policy / retry / circuit breaker"]
    Gateway --> Gemini["Gemini adapter"]
    Gateway --> Groq["Groq adapter"]
    Gemini --> GM["Gemini API"]
    Groq --> GQ["Groq API"]

    Chat --> DB[("PostgreSQL: request history")]
    Gateway --> Live["In-process provider metrics"]
    API --> Analytics["Analytics / monitoring / settings APIs"]
    Analytics --> DB
    Analytics --> Live
    Analytics --> Redis
    Analytics --> Routing
```

The diagram shows logical component relationships, rather than a timestamped execution trace. See [Architecture and reliability design](docs/architecture.md) for the request lifecycle, failure handling and data semantics.

## Technology stack

| Layer | Technologies |
| --- | --- |
| Backend | Python, FastAPI, Pydantic, HTTPX, asyncio |
| LLM providers | Google Gemini, Groq |
| Cache and rate limiting | Redis |
| Persistence | PostgreSQL, SQLAlchemy, asyncpg, Alembic |
| Frontend | React, TypeScript, Vite, Tailwind CSS, TanStack Query, Axios, React Router, Lucide |
| Visualization | SVG and CSS, data-driven charts |
| Local infrastructure | Docker Compose for Redis and PostgreSQL |
| API documentation | FastAPI OpenAPI / Swagger UI |

## Developer console

| Page | Purpose |
| --- | --- |
| Overview | Gateway KPIs, provider circuits, routing orbit and recent requests |
| LLM Playground | Submit prompts with provider preference, temperature, max tokens and optional caching |
| Providers | Compare configured/observed models, circuit settings, live and historical provider metrics |
| Live Monitoring | Gateway liveness, circuit state, Redis counters, rate limiting and hourly/daily trends |
| Request Logs | Server-filtered, paginated PostgreSQL history with per-request routing details |
| Cost & Usage | Recorded token counts, estimated costs, cost coverage and historical charts |
| Settings | Read-only runtime configuration and editable local appearance preferences |

A clean screenshot capture checklist is provided in [docs/screenshots](docs/screenshots/README.md).

## Local setup

The following commands are for Windows PowerShell. Install Python, Node.js/npm, Git and Docker Desktop before starting; use versions compatible with the dependency manifests in the repository.

### 1. Clone the repository

```powershell
git clone https://github.com/JayanthC6/NEXUSLLM.git NexusLLM
cd NexusLLM
```

If the repository is already cloned, run the remaining commands from the existing project root.

### 2. Configure secrets and start the infrastructure

Create the root `.env` from the supplied example if it does not already exist:

```powershell
Copy-Item .env.example .env
```

Edit the root `.env` and choose a local PostgreSQL password:

```dotenv
POSTGRES_PASSWORD=replace_with_a_local_password
```

Start the two infrastructure services:

```powershell
docker compose up -d
docker compose ps
```

| Service | Host address | Container image |
| --- | --- | --- |
| Redis | `127.0.0.1:6389` | `redis:7-alpine` |
| PostgreSQL | `127.0.0.1:15433` | `postgres:16-alpine` |

Both ports are bound to loopback. Named volumes preserve local data across container restarts. Wait for healthy container status. The PostgreSQL password is applied when a new data directory is initialized; changing the environment variable alone does not reset the password of an existing database volume.

### 3. Configure and start FastAPI

Open a terminal in the backend folder:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If the virtual environment already exists, activate it instead of recreating it.

Create `backend/.env` using the backend's example file as a starting point. The minimum required credentials and the local connection settings are:

```dotenv
GEMINI_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key
DB_PASSWORD=your_chosen_local_postgres_password

GEMINI_MODEL=gemini-3.1-flash-lite
GROQ_MODEL=openai/gpt-oss-20b

DB_HOST=127.0.0.1
DB_PORT=15433
DB_NAME=nexusllm
DB_USER=nexusllm_user
REDIS_URL=redis://127.0.0.1:6389/0
```

The value of `DB_PASSWORD` must match your initialized PostgreSQL credentials. Use your own provider API keys. The listed model IDs are the locally verified configuration at the time of development; provider availability can change.

Apply database migrations and start the API:

```powershell
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 9000
```

- API: http://127.0.0.1:9000
- Swagger UI: http://127.0.0.1:9000/docs
- OpenAPI JSON: http://127.0.0.1:9000/openapi.json

### 4. Configure and start React

In a separate terminal, navigate to `NexusLLM/frontend`:

```powershell
npm ci
```

Create `frontend/.env` if it doesn't already exist:

```powershell
Copy-Item .env.example .env
```

Verify the values:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:9000
VITE_API_DOCS_URL=http://127.0.0.1:9000/docs
```

```powershell
npm run dev
```

Open **http://localhost:5174**. Vite is configured to use port 5174. Keep FastAPI and both Docker services running.

> The frontend only contains public API URLs. Never put Gemini/Groq credentials or database secrets in Vite environment variables.

## API reference

All URLs below are relative to the FastAPI base URL.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Service metadata |
| GET | `/health` | Application liveness |
| POST | `/api/v1/chat` | Generate an LLM response |
| GET | `/api/v1/providers` | Registered providers |
| GET | `/api/v1/circuits` | Circuit states and recovery flags |
| GET | `/api/v1/metrics` | Live provider, cache and rate-limit telemetry |
| GET | `/api/v1/analytics/overview` | Historical gateway KPIs |
| GET | `/api/v1/analytics/providers` | Historical final-provider aggregates |
| GET | `/api/v1/analytics/requests` | Filtered and paginated request history |
| GET | `/api/v1/analytics/timeseries` | Hourly or daily recorded buckets |
| GET | `/api/v1/analytics/costs` | Recorded token estimates, costs and coverage |
| GET | `/api/v1/settings` | Allowlisted public runtime configuration |

The interactive Swagger UI is the authoritative description of request and response schemas.

### Example chat request

```powershell
$body = @{
    prompt = "Explain API gateways in one sentence."
    provider = "auto"
    temperature = 0.2
    max_tokens = 256
    use_cache = $false
} | ConvertTo-Json

Invoke-RestMethod `
    -Uri "http://127.0.0.1:9000/api/v1/chat" `
    -Method POST `
    -ContentType "application/json" `
    -Body $body
```

This sends a real upstream LLM request and may consume provider quota or credits. The response includes provider, model, content, provider/gateway latency, cache-hit flag, fallback flag, attempted/skipped provider arrays, retry count and token counts where available.

Explicit provider preferences are not strict provider pinning: the other provider may be attempted if the preferred provider has an eligible failure.

Example read-only analytics requests:

```powershell
Invoke-RestMethod "http://127.0.0.1:9000/api/v1/analytics/overview?days=7"
Invoke-RestMethod "http://127.0.0.1:9000/api/v1/analytics/requests?days=7&page=1&page_size=20&status_code=429"
Invoke-RestMethod "http://127.0.0.1:9000/api/v1/analytics/timeseries?days=7&interval=day"
Invoke-RestMethod "http://127.0.0.1:9000/api/v1/settings"
```

### Default runtime configuration

| Setting | Default |
| --- | --- |
| Provider models | Gemini 3.1 Flash-Lite, Groq gpt-oss-20b |
| HTTP request timeout | 30 s |
| Provider attempt timeout | 8 s |
| Gateway service deadline | 20 s |
| Maximum retries per provider | 1 (in addition to the first attempt) |
| Retry base delay | 0.5 s |
| Failure threshold | 3 |
| Circuit recovery cooldown | 30 s |
| Cache enabled / TTL | True / 300 s |
| Rate limiting enabled | True |
| Rate limit / window | 10 requests / 60 s |

These are the verified local default values, not immutable constants. Environment overrides take effect through backend settings. Query `GET /api/v1/settings` to inspect effective configuration.

## Project layout

```text
NexusLLM/
├── backend/
│   ├── app/
│   │   ├── api/             # Chat, analytics and settings routers
│   │   ├── core/            # Configuration, database, Redis, pricing
│   │   ├── models/          # Database models
│   │   ├── providers/       # Provider abstractions and adapters
│   │   ├── schemas/         # Pydantic contracts
│   │   ├── services/        # Gateway, routing, retry, circuits, metrics
│   │   └── main.py
│   ├── alembic/
│   ├── tests/              # Manual integration scripts
│   ├── alembic.ini
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   ├── context/
│   │   ├── pages/
│   │   ├── types/
│   │   └── utils/
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.ts
├── docs/
├── .env.example
├── .gitignore
├── docker-compose.yml
└── README.md
```

Generated and private files are intentionally omitted from the diagram.

## Verification

The local build and ESLint validation passed after resolving React Fast Refresh export errors. Redis connectivity, cache round-trip, PostgreSQL connectivity, real Gemini/Groq generation, simulated provider failure/fallback, circuit recovery, API analytics and the seven connected frontend pages were exercised during development.

Run the three local infrastructure checks without hitting upstream model APIs:

```powershell
# From backend/ with the virtual environment active
python -m tests.test_redis_manual
python -m tests.test_cache_manual
python -m tests.test_database_manual
```

Frontend checks:

```powershell
# From frontend/
npm run lint
npm run build
```

See [Testing and verification](docs/testing.md) for the verification scope and reproducible test descriptions.

## Limitations and future work

- The gateway currently integrates two model providers; it can be extended by implementing additional adapters.
- Circuit states and live provider telemetry are process-local. PostgreSQL history persists, but this MVP has not demonstrated distributed circuit coordination or multi-instance routing consistency.
- The retry system is deadline-aware, but the gateway-service deadline does not imply the complete HTTP request (including Redis, logging and database work) always finishes within the same bound.
- Retries and fallback attempts can increase token usage, latency and actual provider charges.
- Recorded costs are estimates using configured model pricing. Requests with missing cost data are excluded from the sum; failed upstream attempts and retries may not be fully accounted for.
- Per-provider P95, provider-level input/output token splits, and a fully timed per-attempt trace are not exposed by the current API. The frontend does not fabricate those values.
- Current monitoring uses polling, not a real-time streaming or distributed tracing platform.
- This project has been validated locally; it has not established production throughput, SLA, or high-availability guarantees through load tests.
- The developer console is intended for local use. Authentication/authorization, tenant-aware isolation, private deployment controls and a comprehensive automated integration suite are important next steps before public exposure.

## Security

Keep all actual `.env` files, API credentials, database secrets and connection strings out of source control. Example files contain placeholders only. The settings endpoint uses explicit response fields and does not serialize the private configuration object.

Keep the local backend and infrastructure bound to loopback unless appropriate authentication, authorization and deployment protections are implemented. Do not submit sensitive or production data to upstream LLM providers without a suitable data-handling policy.

## Author

Jayanth — [GitHub](https://github.com/JayanthC6)
